"""Bilingual guidance for the synchronous Apollo API and its archived batch URL."""
from __future__ import annotations

import json
import re

from runtime_localize_openapi_zh import frontmatter_value, replace_frontmatter_value, split_frontmatter


# The old direct API's prose survives in both authored MDX and the search
# operation's description. Use one editorial source for pages and public specs.
_GUIDANCE = {
    'post_apollo_mixed_people_api_search': (
        ('Find people by name, title, location or organization.',
         'Search by name with `q_person_name` or by text with `q_keywords`. Results appear in `people`. '
         'Use `page` from 1 to 500 and `per_page` from 1 to 100. Each successful search is billed.\n\n'
         'People Search rejects `q_organization_keyword_tags[]` with HTTP 400. To filter by company tags, '
         'first call `POST /apis/v1/apollo/mixed_companies/search` with `q_organization_keyword_tags[]=robotics`. '
         'Pass the matching company IDs as repeated `organization_ids[]` query parameters or a JSON object such as `{"organization_ids":["ORG1"]}`. '
         'Stop if no companies match. Omitting the IDs would search across all companies. The two calls are billed separately.'),
        ('按姓名、职位、地区或公司查找人员。',
         '用 `q_person_name` 按姓名查找，用 `q_keywords` 做全文检索。结果在 `people` 数组中。'
         '`page` 取 1 至 500，`per_page` 取 1 至 100。每次成功搜索均计费。\n\n'
         '人员搜索传入 `q_organization_keyword_tags[]` 会返回 HTTP 400。按公司标签找人时，先用 '
         '`q_organization_keyword_tags[]=robotics` 调用 `POST /apis/v1/apollo/mixed_companies/search`，'
         '再把匹配的公司 ID 作为重复的 `organization_ids[]` 查询参数或 JSON 对象 `{"organization_ids":["ORG1"]}` 传给人员搜索。若没有匹配的公司，请停止查询，'
         '否则省略 ID 会搜索所有公司。两次调用分别计费。')),
    'post_apollo_mixed_companies_search': (
        ('Find companies by keyword tags, name, domain, location or funding.',
         'Repeat `q_organization_keyword_tags[]` in the query or send `{"q_organization_keyword_tags":["robotics"]}` as JSON. '
         'Use `page` from 1 to 500 and `per_page` from 1 to 100. '
         'Read `organizations` across the relevant pages. Use each `id` in `organization_ids[]` to narrow People Search.'),
        ('按关键词标签、名称、域名、地区或融资情况查找公司。',
         '可重复传入查询参数 `q_organization_keyword_tags[]`，或提交 JSON 对象 `{"q_organization_keyword_tags":["robotics"]}`。`page` 取 1 至 500，`per_page` 取 1 至 100。'
         '逐页读取 `organizations`，可将每家公司的 `id` 作为 `organization_ids[]` 传给人员搜索。')),
    'post_apollo_people_match': (
        ('Look up one person using an identifier such as an email address or a person ID.',
         'Send at least one identifier in a JSON object, for example `{"email":"person@example.org"}`. '
         'You can also supply identifiers in the query. Send each field only once. Check `person` for a match, '
         'as it can be null. Set `reveal_personal_emails` to `true` to request available personal emails.\n\n'
         'Only synchronous matching is available. Omit `webhook_url`. Omit `reveal_phone_number`, `run_waterfall_email`, '
         '`run_waterfall_phone` and `poll_only` or set them to `false`.'),
        ('通过邮箱或人员 ID 等标识查询单个人员。',
         '在 JSON 对象中至少提供一个标识，例如 `{"email":"person@example.org"}`。也可以在查询参数中传递标识，'
         '每个字段只传一次。检查 `person` 是否为空以确认是否匹配。将 `reveal_personal_emails` 设为 `true` 可请求可用的个人邮箱。\n\n'
         '仅支持同步查询。请省略 `webhook_url`。`reveal_phone_number`、`run_waterfall_email`、'
         '`run_waterfall_phone` 和 `poll_only` 只能省略或设为 `false`。')),
    'get_apollo_organizations_enrich': (
        ('Find a company record by domain, website or LinkedIn URL.',
         'Provide at least one of `domain`, `website` or `linkedin_url`. Use a bare domain such as `example.org` '
         'or a full HTTP or HTTPS URL for either URL field. `name` can help disambiguate a match but is insufficient alone. '
         'If `organization` is present, use its `id` to look up company details or job postings.'),
        ('通过域名、网站或 LinkedIn 链接查询公司资料。',
         '`domain`、`website` 和 `linkedin_url` 至少传一项。域名可填写 `example.org`，两个网址字段需填写完整的 HTTP 或 HTTPS 链接。'
         '`name` 可辅助匹配，不能单独使用。若返回 `organization` 对象，可用其 `id` 查询公司详情或招聘信息。')),
    'get_apollo_organizations_id': (
        ('Retrieve an organization by its Apollo ID.',
         'Replace `{id}` in the path with the company ID from Organization Search or Organization Enrichment. '
         'Use only ASCII letters, digits, underscores and hyphens. Check `organization` for the result.'),
        ('通过 Apollo 公司 ID 查询公司详情。',
         '将路径中的 `{id}` 替换为公司搜索或公司信息补充返回的 ID。ID 仅包含英文字母、数字、下划线和短横线。结果在 `organization` 中。')),
    'get_apollo_organizations_organization_id_job_postings': (
        ('List job postings for one company by Apollo organization ID.',
         'Replace `{organization_id}` with the company ID using only ASCII letters, digits, underscores and hyphens. '
         'Use positive integers for `page` and `per_page`. Read the listings from `organization_job_postings`.'),
        ('通过 Apollo 公司 ID 查询该公司的招聘信息。',
         '将 `{organization_id}` 替换为公司 ID，仅使用英文字母、数字、下划线和短横线。'
         '`page` 和 `per_page` 均为正整数。职位列表在 `organization_job_postings` 中。')),
    'post_apollo_news_articles_search': (
        ('Find news articles about one or more companies.',
         'Send at least one company ID using `organization_ids[]` in the query or `{"organization_ids":["ORG1"]}` in JSON. '
         'Omitting the IDs returns HTTP 400. '
         'Filter by `categories[]` and set dates with `published_at[min]` or `published_at[max]` in `YYYY-MM-DD` format. '
         'Use a positive integer for `page` and set `per_page` to 1–25. Read `news_articles` for the results.'),
        ('查询一家或多家公司的相关新闻。',
         '至少提供一个公司 ID，可传查询参数 `organization_ids[]` 或 JSON 对象 `{"organization_ids":["ORG1"]}`。缺失时返回 HTTP 400。可用 `categories[]` 筛选分类，'
         '用 `published_at[min]` 或 `published_at[max]` 限定日期，格式为 `YYYY-MM-DD`。'
         '`page` 为正整数，`per_page` 取 1 至 25。结果在 `news_articles` 中。')),
}


def guidance(operation, language):
    identity = operation.get('operationId')
    status = operation.get('x-aisa-status')
    if identity == 'post_apollo_people_bulk_match' and status == 'disabled':
        if language == 'zh':
            return '批量人员匹配已停用。', '此路径返回 HTTP 404。单人查询可使用 `POST /apis/v1/apollo/people/match`，每次请求独立计费。'
        return 'Bulk People Enrichment is disabled.', 'This path returns HTTP 404. Use `POST /apis/v1/apollo/people/match` for one person per request. Each request is billed separately.'
    if status == 'enabled' and operation.get('x-aisa-validation') == 'runtime' and identity in _GUIDANCE:
        return _GUIDANCE[identity][1 if language == 'zh' else 0]


def refresh_page(text, operation, language):
    copy = guidance(operation, language)
    marker = '{/* aisa-apollo-intro:start */}'
    end = '{/* aisa-apollo-intro:end */}'
    if not copy and marker not in text:
        return text
    header, body = split_frontmatter(text)
    body = re.sub(re.escape(marker) + '.*?' + re.escape(end) + r'\n*', '', body, count=1, flags=re.S)
    # A changed status or a different contract must retire the old instructions.
    headline = copy[0] if copy else frontmatter_value(header, 'title')
    if frontmatter_value(header, 'description') is None:
        header += '\ndescription: ' + json.dumps(headline, ensure_ascii=False)
    else:
        header = replace_frontmatter_value(header, 'description', headline)
    if copy:
        legacy = '{/* 正文与 openapi spec 的 operation description 同步维护：改一处请同步另一处 */}'
        body = re.sub(re.escape(legacy) + r'\n\n[^\n]+\n\n', '', body, count=1)
        if operation.get('x-aisa-status') == 'disabled':
            body = re.sub(r'^(?:import McpSetup .*|<McpSetup />|\[.*?\]\(https://aisa\.one/mcp\?from=.*?\))\n+', '', body, flags=re.M)
        intro = f'{marker}\n{copy[1]}\n{end}\n\n'
        if '<McpSetup />' in body:
            body = body.replace('<McpSetup />', intro + '<McpSetup />', 1)
        else:
            body = '\n' + intro + body.lstrip()
    return '---\n' + header + '\n---\n' + body
