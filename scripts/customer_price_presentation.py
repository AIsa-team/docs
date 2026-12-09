"""Customer price copy from published declarations, without supplier arithmetic.

Reference totals and customer unit prices have already been priced by Runtime.
Never multiply those totals again or promote a supplier rate/estimator to a
customer tariff. The only local conversion is integer customer micro-USD, and
the declared cache share of that same customer price (rounded as Runtime does).
"""
from decimal import Decimal, InvalidOperation
import re


def usd(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount < 0:
        return None
    return '$' + (format(amount, 'f').rstrip('0').rstrip('.') if amount % 1 else format(amount, '.0f'))


def customer_micros(pricing):
    value = pricing.get('customer_micros_usd')
    return value if type(value) is int and value >= 0 else None


def reference_total(pricing):
    if (pricing.get('reference_unavailable') or pricing.get('estimate_unavailable_reason')
            or pricing.get('estimate_source') == 'unavailable'):
        return None
    return usd(pricing.get('default_request_estimate_usd'))


# Resources a charge_once endpoint charges once (runtime x-aisa-pricing
# charge_scope "per_resource"): (English name, Chinese measure word + name,
# English and Chinese wording of the answer that is charged).
CHARGED_RESOURCES = {
    'booking': ('booking', '笔预订', 'shows the booking confirmed', '显示预订已确认'),
}


def charged_resource(pricing):
    """The resource a charge_once price is charged once for, or None."""
    resource = pricing.get('charged_resource')
    if pricing.get('charge_scope') != 'per_resource' or not isinstance(resource, str):
        return None
    return resource if re.fullmatch(r'[a-z][a-z0-9_.-]{0,63}', resource) else None


def per_resource_summary(total, resource, zh):
    en_name, cn_name, en_event, cn_event = CHARGED_RESOURCES.get(
        resource, (resource.replace('_', ' '), '个' + resource.replace('_', ' '), 'is first answered as billable', '首次返回可计费结果'))
    if zh:
        return (f'公开参考价格：每{cn_name} {total} USD，只收一次。'
                f'只有第一次{cn_event}的调用收费，之后对同一{cn_name[1:]}的调用不收费。')
    return (f'Published reference price: {total} USD per {en_name}, charged once. '
            f'Only the first call that {en_event} is charged; later calls about the same {en_name} are free.')


def price_family(pricing):
    kind = pricing.get('kind')
    if kind in {'no_customer_charge', 'fixed_request', 'metered_event', 'metered_result', 'model_catalog', 'unpriced'}:
        return kind
    if kind == 'fixed_success' and pricing.get('customer_pricing') == 'fixed_success':
        return kind
    if kind:
        return 'unknown'
    if pricing.get('customer_pricing') == 'fixed_success':
        return 'fixed_success'
    cost = pricing.get('cost_contract')
    if cost in {'fixed_success', 'request_formula', 'plan_units'}:
        # A fixed supplier label can still use a request-dependent estimator.
        return 'request_dependent'
    if cost == 'response_count':
        return 'result_dependent'
    if cost in {'response_components', 'response_sku'}:
        return 'components'
    if cost in {'response_usd', 'response_units'}:
        return 'usage'
    return 'unknown'


def literal(text):
    """Keep declaration text from turning into MDX/HTML or forged headings."""
    return ''.join(f'&#{ord(c)};' if c in '<>{}[]\\`*_|\n\r' else c for c in str(text))


def event_description(pricing, zh):
    description = pricing.get('description')
    if not isinstance(description, str) or not description.strip():
        return ''
    # The metering identity is not a price or customer condition.
    meter = pricing.get('meter')
    if isinstance(meter, str) and meter:
        description = re.sub(r'^Publication is metered under ' + re.escape(meter)
                             + r'(?::<[^>]+>)?\.\s*', '', description)
        description = re.sub(r'^Each platform target that publishes successfully is metered once under '
                             + re.escape(meter) + r'(?::<[^>]+>)?, including after retries\.\s*',
                             'Publication retries do not incur duplicate charges. ', description)
    # Replace only recognized clauses, keeping all other customer conditions.
    # In particular, recognizing the rates must not discard a new fee or waiver.
    if zh and meter == 'social.post.published':
        description = re.sub(
            r'Each platform target is charged separately, only once it is published: '
            r'an X post costs (\$[\d.]+), or (\$[\d.]+) when its effective text contains a URL '
            r'\(media URLs do not select the text-URL price\); a post on any other platform costs (\$[\d.]+)\.',
            lambda m: f'每个成功发布的目标单独收费：X 普通帖子 {m[1]} USD；正文含链接 {m[2]} USD'
                      f'（媒体链接不影响价格）；其他平台 {m[3]} USD。', description)
        translations = {
            'Not charged in the current period.': '当前周期不收费。',
            'Publication retries do not incur duplicate charges.': '发布重试不会重复收费。',
            'One post may target X together with other platforms.': '同一帖子可以同时发布到 X 和其他平台。',
            "A failed target is not charged, and a target whose own charge is refused (insufficient balance or the request's maximum price) fails alone while the other targets publish.":
                '发布失败的目标不收费；某个目标因余额不足或超过请求最高限价被拒付时，仅该目标失败，其他目标继续发布。',
            'A failed target is not charged.': '发布失败的目标不收费。',
            'Draft creation is free.': '创建草稿免费。',
            "Accepted or unknown responses remain pending; only verified native publication settles each target's charge once.":
                '已受理或结果未知的目标保持待确认状态；确认发布后，每个目标仅结算一次费用。',
            'Send X-AISA-Cost-Mode: quote to get the total before publishing.': '发布前可通过报价功能获取总费用。',
        }
        for source, translated in translations.items():
            description = description.replace(source, translated)
    return literal(description.strip())


def domain_day_summary(pricing, zh):
    amount = usd(pricing.get('customer_unit_price_usd'))
    if not amount:
        return ''
    lead = (f'参考价格：每个发送域名每天 {amount} USD。' if zh else
            f'Reference price: {amount} USD per sending domain per day.')
    terms = pricing.get('description')
    if not isinstance(terms, str) or not terms.strip():
        return lead
    if zh:
        translations = (
            (r'A quote \(confirm=false\) costs (USD \$[\d.]+) per successful request and gives the actual initial term \((\d+–\d+) days\), total price, and renewal price\.',
             r'每次成功报价请求（confirm=false）收费 \1。报价包含实际首购周期（\2 天）、总价及续费价格。'),
            (r'A confirmed purchase is charged at the actual domain cost, up to the accepted quote\.',
             '确认购买后按域名的实际费用从钱包扣款，最高不超过已接受的报价。'),
            (r'The standard renewal is (\$[\d.]+) per domain per (\d+) days\.',
             r'标准续费价格为每个域名每 \2 天 \1 USD。'),
            (r'Wallet collection is scheduled (\w+) days before expiry by default, with a payment cutoff (\w+) days before expiry\.',
             lambda m: '默认在到期前 {} 天从钱包扣款，付款截止时间为到期前 {} 天。'.format(
                 {'five': '5'}.get(m[1], m[1]), {'four': '4'}.get(m[2], m[2]))),
        )
        for source, translated in translations:
            terms = re.sub(source, translated, terms)
    return lead + ' ' + literal(terms.strip())


def fixed_conditions(pricing, zh):
    """Preserve customer-relevant conditions from the existing typed tariff."""
    description = pricing.get('description', '')
    if not isinstance(description, str):
        return ''
    parts = []
    if ('Failed or unknown outcomes are not charged.' in description or
            'A run that did not succeed is never charged:' in description):
        parts.append('失败或结果未知时不收费。' if zh else 'Failed or unknown outcomes are not charged.')
    if 'A refused or failed call, or one whose outcome is unknown, is not charged.' in description:
        parts.append('请求被拒绝、失败或结果未知时不收费。' if zh else
                     'Refused or failed calls, and calls with unknown outcomes, are not charged.')
    if 'X accounts are not accepted.' in description:
        parts.append('不支持 X 账户。' if zh else 'X accounts are not supported.')
    if 'Needs an X account.' in description:
        parts.append('需要 X 账户。' if zh else 'An X account is required.')
    if 'This is the price on every plan;' in description:
        parts.append('所有套餐价格相同。' if zh else 'The same price applies on every plan.')
    cache = re.search(r'Repeated identical requests within (\d+) (minutes|hours) are served from cache at no charge', description)
    if cache:
        duration, unit = cache.groups()
        parts.append(f'{duration} {"分钟" if unit == "minutes" else "小时"}内的相同请求命中缓存时免费。' if zh else
                     f'Identical requests served from cache within {duration} {unit} are free.')
        if 'force a fresh read, which is charged' in description:
            parts.append('强制刷新按次收费。' if zh else 'A forced refresh is charged.')
    return ' '.join(parts)


def fixed_request_summary(pricing, zh):
    def t(en, cn): return cn if zh else en
    unavailable = t('Price unavailable.', '价格暂不可用。')
    # An explicit failed reference must not fall back to a stale scalar amount.
    if (pricing.get('reference_unavailable') or pricing.get('estimate_unavailable_reason')
            or pricing.get('estimate_source') == 'unavailable'):
        return unavailable
    parts = []
    micros = customer_micros(pricing)
    amount = usd(Decimal(micros) / 1_000_000) if micros is not None else reference_total(pricing)
    resource = 'cache_hit_share_bps' in pricing
    if amount:
        if resource:
            parts.append(t(f'Normal-tier reference price: {amount} USD per delivered read.', f'普通用户参考价格：每次成功交付查询 {amount} USD。'))
            parts.append(t('A delivered read is an entity with at least one requested field, or one page of a result set.',
                           '一次交付指返回至少一个请求字段的实体，或一页结果集。'))
            parts.append(t('A read that delivers nothing is not charged.', '未交付查询结果时不收费。'))
            share = pricing['cache_hit_share_bps']
            if micros is not None and type(share) is int and 0 < share <= 10000:
                # Resource execution skips the store when no hit price is
                # published (share=0); only a positive share offers reuse.
                cached = (micros * share + 9999) // 10000
                cached_amount = usd(Decimal(cached) / 1_000_000)
                parts.append(t(f'Stored result: {cached_amount} USD.', f'使用已存结果：{cached_amount} USD。'))
        elif pricing.get('estimate_source') == 'configured_fixed_price':
            parts.append(t(f'Published reference price: {amount} USD per completed job.', f'公开参考价格：每个完成的任务 {amount} USD。'))
        elif micros is not None:
            parts.append(t(f'Published reference price: {amount} USD per successful request.', f'公开参考价格：每次成功请求 {amount} USD。'))
        else:
            # kind alone does not make an arbitrary reference estimator a tariff.
            parts.append(t(f'Default request estimate: {amount} USD.', f'默认请求预估费用：{amount} USD。'))
    variants = pricing.get('variants')
    if isinstance(variants, dict):
        if parts and variants:
            parts[0] = t('Default option: ', '默认选项：') + parts[0]
        for name, variant in sorted(variants.items()):
            if not isinstance(variant, dict):
                continue
            label = literal(name)
            if variant.get('status') == 'disabled':
                parts.append(t(f'{label}: unavailable.', f'{label}：暂不可用。'))
            else:
                # Variants inherit the parent's delivered-read unit, not its price.
                child = dict(variant, kind='fixed_request')
                if resource and 'cache_hit_share_bps' not in child:
                    child['cache_hit_share_bps'] = pricing['cache_hit_share_bps']
                child.pop('variants', None)
                parts.append(f'{label}: ' + fixed_request_summary(child, zh))
    conditions = fixed_conditions(pricing, zh)
    if conditions:
        parts.append(conditions)
    return ' '.join(parts) or unavailable


def pricing_summary(pricing, language='en'):
    if not isinstance(pricing, dict) or not pricing:
        return ''
    zh = language == 'zh'
    def t(en, cn): return cn if zh else en
    family = price_family(pricing)
    if family == 'no_customer_charge':
        summary = t('No additional charge for this operation.', '此操作不另收费。')
        description = pricing.get('description', '')
        if isinstance(description, str):
            if 'Ad spend is billed by the ad platform to the connected ad account, never by AIsa.' in description:
                summary += ' ' + t('Ad spend is billed separately by the ad platform to your connected ad account.',
                                   '广告投放费用由广告平台向已连接的广告账户另行收取。')
            if "cancellation may complete an existing job's settlement" in description:
                summary += ' ' + t('Cancelling may still settle charges for the existing job.', '取消任务时仍可能结算该任务已产生的费用。')
            if "the task's charge settles when it ends" in description:
                summary += ' ' + t("The task's charge is settled when it ends.", '任务本身的费用在任务结束时结算。')
        return summary
    if family == 'unpriced':
        return t('Historical archive: disabled, cannot be called, and no price is published.',
                 '历史归档接口：已停用，不可调用，价格未发布。')
    if family == 'request_dependent' and pricing.get('unit') == 'domain_day' and not (
            pricing.get('reference_unavailable') or pricing.get('estimate_unavailable_reason') not in (None, '', 'request_dependent_units')):
        summary = domain_day_summary(pricing, zh)
        if summary:
            return summary
    if family == 'fixed_request':
        summary = fixed_request_summary(pricing, zh)
    elif family == 'metered_event':
        summary = event_description(pricing, zh) or t('Charged per successful event; price unavailable.', '按成功事件收费；价格暂不可用。')
        if summary in (t('Not charged in the current period.', '当前周期不收费。'),
                       t('Publication retries do not incur duplicate charges. Not charged in the current period.',
                         '发布重试不会重复收费。 当前周期不收费。')):
            return summary
    elif family == 'model_catalog':
        # Runtime carries the selected model's billing units and the n semantics.
        description = pricing.get('description', '')
        if not isinstance(description, str):
            description = ''
        if 'whatever n is' in description:
            summary = t('Price depends on the selected model. Fixed-price models charge once per request, regardless of n; token-priced models charge for actual token usage.',
                        '价格取决于所选模型。固定价模型每次请求收取一次费用，不随 n 改变；按 token 定价的模型按实际用量收费。')
        elif 'per second, per request or by tokens' in description:
            summary = t('Price depends on the model, resolution and duration; the selected model is billed per second, per request or by token usage.',
                        '价格取决于模型、分辨率和时长；按所选模型的每秒、每次请求或 token 用量价格计费。')
        else:
            summary = t('Price depends on the selected model and request options.', '价格取决于所选模型和请求选项。')
        if 'The charge is held at submission and settled when the task ends.' in description:
            summary += ' ' + t('The charge is held at submission and settled when the task ends.',
                               '提交任务时预留费用，任务结束时结算。')
    else:
        total = reference_total(pricing)
        if family == 'fixed_success' and total and charged_resource(pricing):
            summary = per_resource_summary(total, charged_resource(pricing), zh)
        elif family == 'fixed_success' and total:
            summary = t(f'Published reference price: {total} USD per successful request.', f'公开参考价格：每次成功请求 {total} USD。')
        else:
            leads = {
                'request_dependent': ('Request pricing.', '请求费用。'),
                'result_dependent': ('Charged for the actual billable results.', '按实际计费结果数量收费。'),
                'components': ('Charged for the combined usage of the billable components.', '按各计费项目的实际用量合计收费。'),
                'metered_result': ('Charged for actual usage when the job completes.', '任务完成后按实际用量收费。'),
                'usage': ('Usage-based pricing.', '按实际用量收费。'),
                'unknown': ('Billing method unavailable.', '计费方式暂不可用。'),
            }
            summary = t(*leads.get(family, ('Price unavailable.', '价格暂不可用。')))
            # Only an explicitly CUSTOMER-priced unit can be shown as a tariff.
            unit_price = usd(pricing.get('customer_unit_price_usd'))
            if (pricing.get('reference_unavailable') or
                    pricing.get('estimate_unavailable_reason') not in (None, '', 'request_dependent_units')):
                unit_price = None
            if unit_price is not None:
                summary += ' ' + t(f'Published reference price: {unit_price} USD per billable unit.', f'公开参考价格：每计费单位 {unit_price} USD。')
            if total is not None:
                summary += ' ' + t(f'Default request estimate: {total} USD.', f'默认请求预估费用：{total} USD。')
                if family != 'unknown':
                    summary += ' ' + t('The final charge depends on actual usage.', '最终费用以实际用量为准。')
            elif unit_price is None and family not in {'fixed_success', 'unknown'}:
                summary += ' ' + t('A price estimate is not currently available.', '当前暂无预估金额。')
            if family == 'unknown':
                # An unrecognized rule may still carry an explicit customer
                # unit or estimate. Preserve that fact, but never append the
                # account-specific quote caveat used by known tariffs.
                if total is None and unit_price is None:
                    summary += ' ' + t('No price estimate is currently available.', '当前暂无预估金额。')
                return summary
    description = pricing.get('description', '')
    if (family == 'fixed_request' and isinstance(description, str)
            and 'This is the price on every plan;' in description):
        return summary
    return summary + ' ' + t('Your account price may differ; use a request quote where supported.',
                            '账户适用价格可能不同；支持报价的接口可按实际请求获取报价。')


def customer_price_card(pricing, language='en'):
    """Return a concise top-of-page price line when a customer amount exists.

    The detailed pricing summary belongs with the endpoint explanation. The
    card is only a scan-friendly copy of a published customer amount; missing,
    unavailable, model-dependent, and no-charge declarations stay in the
    detailed cost rules instead of becoming a duplicate top tip.
    """
    if not isinstance(pricing, dict) or not pricing:
        return ''
    family = price_family(pricing)
    if family in {'unpriced', 'model_catalog', 'no_customer_charge'}:
        return ''
    summary = pricing_summary(pricing, language).strip()
    if not summary:
        return ''
    summary = re.sub(
        r'\s+(?:Your account price may differ; use a request quote where supported\.|'
        r'账户适用价格可能不同；支持报价的接口可按实际请求获取报价。)\s*$',
        '', summary).strip()
    summary = re.sub(
        r'^(?:Published reference price:\s*|Normal-tier reference price:\s*|'
        r'公开参考价格：\s*|普通用户参考价格：\s*)', '', summary)
    # Request estimates belong in the detailed rules section. Keep the small
    # headline card for published unit prices only.
    if re.search(r'(?:Default request estimate|默认请求预估费用)', summary):
        return ''
    if family == 'unknown':
        summary = re.sub(r'^(?:Billing method unavailable\.\s*|计费方式暂不可用。\s*)', '', summary)
    sentences = re.split(r'(?<=[.!?。！？])\s+', summary)
    if family == 'no_customer_charge':
        return sentences[0]
    if '$' not in summary:
        return ''
    if family == 'fixed_request':
        # A disabled first variant must not become the headline for a later
        # priced variant. Keep that detail in the full pricing section.
        return sentences[0] if '$' in sentences[0] else ''
    if family == 'metered_event':
        # Only use a complete price-bearing sentence. Retry/waiver sentences
        # can precede rates; never turn those into the price headline.
        return next((sentence for sentence in sentences if '$' in sentence), '')
    if family in {'request_dependent', 'result_dependent', 'components', 'usage', 'metered_result', 'unknown'}:
        # Prefer the concise sentence carrying the explicit customer amount;
        # the detailed section retains the billing mode and settlement rules.
        for sentence in sentences:
            if '$' in sentence:
                return re.sub(
                    r'^(?:Published reference price:\s*|Normal-tier reference price:\s*|'
                    r'公开参考价格：\s*|普通用户参考价格：\s*)', '', sentence)
    return sentences[0]
