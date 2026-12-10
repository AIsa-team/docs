#!/usr/bin/env python3
"""Render bilingual Tasks from the worker's immutable Runtime release.

Task schemas and customer prices share one release. A valid empty catalog
withdraws pages; acquisition/schema failure preserves the previous publication.
No Task is executed, and live Task endpoints are never a publication fallback.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import re
import shutil
import time

from fetch_runtime_release import (PublicReader, acquire as acquire_release, decode,
                                   validate_current, require, sha, ACQUISITION_SECONDS)
from runtime_contract_artifact import TASK_CATALOG
from readable_contract_notes import safe
from task_pricing import pricing_markdown

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ("en", "zh")
COPY = {
    "en": {
        "group": "Tasks", "tab": "API Reference", "overview": "Overview", "home": "AIsa APIs",
        "intro": "Each Task has one input contract and a normalized result. The API chooses sources using the task's strategy. Availability and fields depend on the selected input; a backup source is not guaranteed.",
        "list": "Available tasks", "task": "Task", "description": "Description",
        "contract": "The request and response panels use the schemas published by this API. Conditional requirements and allowed combinations are part of the request schema. Check the complete schema before combining filters or identities.",
        "examples": "Examples", "examples_intro": "Each request below runs as written; the request panel offers the same examples.",
        "billing": "Billing", "price": "Obtain an input-specific quote by sending the same request with `X-AISA-Cost-Mode: quote`; quoting neither executes the Task nor reserves funds. Execution reserves the estimated request charge and settles under the rules above. Use `X-AISA-Max-Price-USD` to cap the price.",
        "retry": "Use an `Idempotency-Key` when executing a Task. For errors, inspect `error.code`, `error.request_id`, `error.retryable` and `error.retry_hint`. A reconciliation hint requires checking the existing request before retrying; do not assume a pending settlement is a refund.",
        "success": "Successful delivery or a normal empty result", "error": "Error; use the returned HTTP status and retry guidance",
        "accepted": "Job accepted", "job": "Job status and result",
        "async_flow": "## Submit and poll an asynchronous Task\n\n1. Send `POST {path}` with a unique `{idempotency_header}`. To repeat the same submission, reuse the same key and body. HTTP `{submit_status}` returns a Job. Save its `id` and the relative URL in `{poll_location_header}`.\n2. Wait the number of seconds in `{poll_interval_header}`, then call `GET {get_path}` with the same API key, replacing `{{job_id}}` with the returned `id`. You can use the `{poll_location_header}` URL directly with the API origin. Keep polling while `status` is `queued`, `running`, or `settling`.\n3. Stop at `completed`, `failed`, or `cancelled`. For `completed`, read `output`. An `output.status` of `not_found` is a normal empty result. For `failed`, read `error.code`, `error.retryable`, and `error.retry_hint`.\n",
        "commerce": "Commerce", "social": "Social", "creators": "Creators", "people": "People",
        "seo": "SEO", "geo": "GEO (AI visibility)",
        "how": "## How to call a Task\n\nEvery Task is called the same way:\n\n1. Pick a Task from the list below and open its page. The request panel shows its `input` fields and the server URL. Set `AISA_API_BASE` to that URL.\n2. Send `POST /v1/tasks/{task_id}` with the input inside `{\"input\": {...}}`. Add an `Idempotency-Key`. To retry, reuse the same key and body.\n3. Read `status`. `found` and `partial` return data in `result`, and `meta.missing_fields` names each field that no source returned, with a reason. `not_found` is a normal empty result, not an error.\n",
        "how_example": "For example, this request calls `{task_id}`: {summary}.",
        "how_more": "To see the price first, send the same request with `X-AISA-Cost-Mode: quote`. AIsa returns a quote and runs nothing. `X-AISA-Max-Price-USD` caps the price of a run. A few Tasks run as jobs; their page shows how to submit one and poll it. When a Task and an AIsa API do the same job, use the Task. See [Why Tasks come first](/resources/data-apis#why-tasks-come-first).",
    },
    "zh": {
        "group": "任务", "tab": "API 参考", "overview": "概览", "home": "AIsa 自有 API",
        "intro": "每个任务使用统一的输入契约和结果结构。API 按任务策略选择数据源；可用能力和字段取决于具体输入，不保证每组条件都有备用来源。",
        "list": "可用任务", "task": "任务", "description": "说明",
        "contract": "上方请求和响应面板使用此 API 发布的 Schema。条件必填和参数组合限制属于请求契约；组合筛选条件或账号身份前，请查看完整 Schema。",
        "examples": "示例", "examples_intro": "以下请求可直接运行；请求面板中也可选择同样的示例。",
        "billing": "计费", "price": "发送相同请求并带上 `X-AISA-Cost-Mode: quote`，获取与输入对应的报价；报价不执行任务，也不预扣资金。实际执行时预扣预计请求费用，按上述规则结算。用 `X-AISA-Max-Price-USD` 设置价格上限。",
        "retry": "执行任务时使用 `Idempotency-Key`。错误时查看 `error.code`、`error.request_id`、`error.retryable` 和 `error.retry_hint`。提示先核对结算时，应先查询原请求再决定是否重试；不能把待结算当作已退款。",
        "success": "成功交付或正常查空", "error": "错误；以实际 HTTP 状态和重试指引为准",
        "accepted": "任务已受理", "job": "任务状态与结果",
        "async_flow": "## 异步提交与结果查询\n\n1. 发送 `POST {path}`，并提供唯一的 `{idempotency_header}`。重发同一笔请求时复用原键和请求体。返回 HTTP `{submit_status}` 表示已受理，请保存任务 `id` 和 `{poll_location_header}` 中的相对地址。\n2. 按 `{poll_interval_header}` 返回的秒数等待，再用同一个 API key 请求 `GET {get_path}`，将 `{{job_id}}` 替换为返回的 `id`。也可以将 `{poll_location_header}` 直接拼到 API 域名后查询。`status` 为 `queued`、`running` 或 `settling` 时继续轮询。\n3. `status` 为 `completed`、`failed` 或 `cancelled` 时停止。`completed` 时读取 `output`，其中 `output.status` 为 `not_found` 表示正常查空。`failed` 时查看 `error.code`、`error.retryable` 和 `error.retry_hint`。\n",
        "commerce": "电商", "social": "社媒", "creators": "达人", "people": "人物与联系",
        "seo": "SEO", "geo": "GEO（AI 可见度）",
        "how": "## 如何调用任务\n\n所有任务的调用方式都一样：\n\n1. 在下方列表中选一个任务，打开它的页面。请求面板列出 `input` 字段和服务器 URL。把 `AISA_API_BASE` 设为这个 URL。\n2. 发送 `POST /v1/tasks/{task_id}`，把输入放在 `{\"input\": {...}}` 里，并带上 `Idempotency-Key`。重试时复用同一个 key 和请求体。\n3. 查看 `status`。`found` 和 `partial` 的数据在 `result` 里，`meta.missing_fields` 列出没有数据源返回的字段及原因。`not_found` 是正常查空，不是错误。\n",
        "how_example": "例如，下面的请求调用 `{task_id}`：{summary}。",
        "how_more": "想先看价格，就在同一个请求上加 `X-AISA-Cost-Mode: quote`：AIsa 只返回报价，不执行。`X-AISA-Max-Price-USD` 设置单次执行的价格上限。少数任务以异步作业运行，页面上写明如何提交和轮询。任务和 AIsa API 能做同一件事时，用任务。详见[为什么先用任务](/zh/resources/data-apis#为什么先用任务)。",
    },
}
# GEO Tasks (what AI assistants and AI apps answer, cite and recommend) keep
# their seo.* ids but get their own navigation group next to SEO.
GEO_TASKS = frozenset({"seo.get_ai_answer", "seo.track_ai_mentions", "seo.get_ai_app_answer"})


def nav_domain(detail: dict) -> str:
    return "geo" if detail["task_id"] in GEO_TASKS else detail["domain"]


# Matches packages/tasklayer/identity.go in AIsaServices: supports both
# 2-segment (domain.action) and 3-segment platform-qualified
# (domain.platform.action) Task IDs.
TASK_ID_RE = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*)?\.[a-z][a-z0-9_]*")
PLATFORM_LABELS = {
    "en": {
        "alibaba-1688": "1688",
        "amazon": "Amazon",
        "temu": "Temu",
        "tiktok-shop": "TikTok Shop",
        "walmart": "Walmart",
    },
    "zh": {
        "alibaba-1688": "1688",
        "amazon": "Amazon",
        "temu": "Temu",
        "tiktok-shop": "TikTok Shop",
        "walmart": "Walmart",
    },
}


def platform_label(platform: str, language: str, detail: dict) -> str:
    label = detail.get("platform_label")
    if isinstance(label, str) and label.strip():
        return label.strip()
    known = PLATFORM_LABELS.get(language, {}).get(platform)
    if known:
        return known
    return " ".join(part.capitalize() for part in re.split(r"[-_]+", platform) if part)


def catalog_ids(listing: dict) -> list[str]:
    if not isinstance(listing.get("data"), list):
        raise ValueError("Task catalog has no data array")
    ids = [row.get("task_id") for row in listing["data"] if isinstance(row, dict)]
    if len(ids) != len(listing["data"]) or any(not isinstance(i, str) or not TASK_ID_RE.fullmatch(i) for i in ids) or len(ids) != len(set(ids)):
        raise ValueError("Task catalog contains invalid or duplicate identities")
    if len({slug(task_id) for task_id in ids}) != len(ids):
        raise ValueError("Task identities collide in documentation paths")
    return sorted(ids)


def release_tasks(contents: dict) -> list[dict]:
    require(TASK_CATALOG in contents, "Runtime release has no Task catalog; deploy the Task publisher first")
    catalog = decode(contents[TASK_CATALOG])
    require(isinstance(catalog, dict) and type(catalog.get("schema_version")) is int and
            catalog["schema_version"] == 1 and isinstance(catalog.get("tasks"), list),
            "Unsupported Runtime Task catalog")
    tasks = catalog["tasks"]
    ids = []
    for task in tasks:
        require(isinstance(task, dict) and set(task) == set(LANGUAGES), "Task languages are incomplete")
        require(all(isinstance(detail, dict) for detail in task.values()), "Invalid Task detail")
        task_id = task["en"].get("task_id")
        ids.append(task_id)
        for language, detail in task.items():
            require(isinstance(detail, dict), "Invalid Task detail")
            if detail.get("task_id") != task_id or detail.get("method") != "POST" or detail.get("path") != f"/v1/tasks/{task_id}":
                raise ValueError(f"{task_id}: inconsistent Task identity")
            for key in ("response_schema", "error_schema"):
                if not isinstance(detail.get(key), dict) or not detail[key]:
                    raise ValueError(f"{task_id}: missing {key}; deploy the shared public contract first")
        require([(e["name"], e["body"]) for e in examples(task["en"])] ==
                [(e["name"], e["body"]) for e in examples(task["zh"])],
                "Task examples differ between languages")
        require(task["en"].get("pricing") == task["zh"].get("pricing") and
                task["en"].get("billing") == task["zh"].get("billing"),
                "Task billing differs between languages")
    require(catalog_ids({"data": [{"task_id": task_id} for task_id in ids]}) == ids,
            "Task catalog identities are not sorted")
    return tasks


def acquire(api: str, reader=None) -> tuple[list[dict], dict]:
    reader = reader or PublicReader(api, time.monotonic() + ACQUISITION_SECONDS)
    current = decode(reader("/public/api-contract/current")[0])
    revision, compiler = current.get("artifact_revision"), current.get("compiler_revision")
    validate_current(current, revision, compiler)
    contents, _, before, _, receipt = acquire_release(revision, compiler, reader)
    require(decode(before) == current, "Current release changed after Task discovery")
    return release_tasks(contents), receipt


def acquired_tasks(directory: Path) -> tuple[list[dict], dict]:
    # The production publisher can pass its existing acquisition, so Raw APIs
    # and Tasks use exactly the same revision, hashes and freshness evidence.
    from export_contract_publication import acquired_input
    receipt, _ = acquired_input(directory)
    return release_tasks(saved_task_catalog(directory, receipt)), receipt


def saved_task_catalog(directory: Path, receipt: dict) -> dict:
    # Saved acquisitions may contain unrelated files. Only the manifest grants
    # membership, and rechecking bytes also covers changes after acquired_input.
    member = next((row for row in receipt["manifest_files"] if row["name"] == TASK_CATALOG), None)
    require(member is not None, "Runtime release has no manifested Task catalog")
    raw = (directory / TASK_CATALOG).read_bytes()
    require(sha(raw) == member["sha256"], "Saved Task artifact hash differs from Runtime manifest")
    return {TASK_CATALOG: raw}


def request_schema(detail: dict) -> dict:
    if isinstance(detail.get("request_schema"), dict) and detail["request_schema"]:
        return copy.deepcopy(detail["request_schema"])
    # Older Social details publish individual metering field contracts. Preserve
    # their JSON Schema constraints, without inventing provider/options policy.
    properties, required = {}, []
    for field in detail["input"]:
        schema = copy.deepcopy(field.get("json_schema") or {})
        if not schema:
            kind = field.get("type", "string")
            schema = {"type": "array", "items": {"type": "string"}} if kind == "string_array" else {"type": kind}
        for key, target in (("min", "minimum"), ("max", "maximum"), ("min_length", "minLength"), ("max_length", "maxLength"), ("enum", "enum"), ("default", "default"), ("description", "description")):
            if field.get(key) is not None:
                schema[target] = field[key]
        properties[field["name"]] = schema
        if field.get("required"):
            required.append(field["name"])
    return {"type": "object", "required": ["input"], "properties": {"input": {"type": "object", "properties": properties, "required": required}}}


EXAMPLE_NAME_RE = re.compile(r"[a-z][a-z0-9_]*")


def examples(detail: dict) -> list[dict]:
    """Documented requests of a Task, or [] for a release that has none.

    Each example's request body must satisfy the Task's own request schema, so
    a page never shows a request that the published contract rejects.
    """
    rows = detail.get("examples")
    if rows is None:
        return []
    task_id = detail.get("task_id")
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{task_id}: invalid examples")
    from jsonschema import Draft202012Validator
    validator = Draft202012Validator(request_schema(detail))
    out, names = [], set()
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"name", "summary", "note", "input"}:
            raise ValueError(f"{task_id}: invalid example")
        name, summary, note, value = row.get("name"), row.get("summary"), row.get("note", ""), row.get("input")
        if (not isinstance(name, str) or not EXAMPLE_NAME_RE.fullmatch(name) or name in names or
                not isinstance(summary, str) or not summary.strip() or not isinstance(note, str) or
                not isinstance(value, dict) or not value):
            raise ValueError(f"{task_id}: invalid example")
        names.add(name)
        body = {"input": copy.deepcopy(value)}
        if not validator.is_valid(body):
            raise ValueError(f"{task_id}: example {name} does not satisfy the request schema")
        out.append({"name": name, "summary": summary.strip(), "note": note.strip(), "body": body})
    return out


def pointer(document: dict, ref: str):
    if not ref.startswith("#/"):
        raise ValueError(f"Only local JSON pointers are supported: {ref}")
    value = document
    for token in ref[2:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        value = value[int(token)] if isinstance(value, list) else value[token]
    return value


def component(schema: dict, name: str) -> dict:
    """Lift referenced schemas into components understood by the docs renderer.

    Keep a finite reference graph, rather than recursively inlining objects.
    Mintlify does not render references into nested $defs, even in OpenAPI 3.1.
    All conditions and reference siblings retain their original semantics.
    """
    from jsonschema import Draft202012Validator
    Draft202012Validator.check_schema(schema)
    targets = {"#": schema}

    def map_schemas(value, transform):
        if not isinstance(value, dict):
            return value
        out = dict(value)
        for key, child in value.items():
            if key in ("$defs", "definitions", "properties", "patternProperties", "dependentSchemas"):
                out[key] = {field: map_schemas(item, transform) for field, item in child.items()}
            elif key in ("allOf", "anyOf", "oneOf", "prefixItems"):
                out[key] = [map_schemas(item, transform) for item in child]
            elif key in ("items", "additionalProperties", "unevaluatedProperties", "unevaluatedItems",
                         "contains", "propertyNames", "if", "then", "else", "not", "contentSchema"):
                out[key] = map_schemas(child, transform)
        return transform(out)

    def discover(value):
        if any(key in value for key in ("$id", "$anchor", "$dynamicRef")):
            raise ValueError("Schema resource identifiers require explicit support before publication")
        if "$ref" in value:
            ref = value["$ref"]
            targets[ref] = schema if ref == "#" else pointer(schema, ref)
        return value

    map_schemas(schema, discover)
    names = {"#": name}
    for index, ref in enumerate(sorted(set(targets) - {"#"})):
        label = re.sub(r"[^a-zA-Z0-9_-]", "_", ref.rsplit("/", 1)[-1])
        # Task component roots have one dot; lifted definitions have two, so
        # they cannot collide with another valid Task/section root.
        names[ref] = f"{name}.{index}_{label}"

    def relocate(value):
        value.pop("$defs", None)
        value.pop("definitions", None)
        if "$ref" in value:
            value["$ref"] = "#/components/schemas/" + names[value["$ref"]]
        return value

    return {names[ref]: map_schemas(target, relocate) for ref, target in targets.items()}



def openapi(tasks: list[dict], language: str, api: str, release=None) -> dict:
    schemas, paths = {}, {}
    c = COPY[language]
    for task in tasks:
        detail = task[language]
        stem = detail["task_id"]
        for kind, schema in (("request", request_schema(detail)), ("response", detail["response_schema"]), ("error", detail["error_schema"])):
            schemas.update(component(schema, stem + "_" + kind))
        ref = lambda kind: {"$ref": "#/components/schemas/" + stem + "_" + kind}
        body = {"schema": ref("request")}
        documented = examples(detail)
        if documented:
            body["examples"] = {e["name"]: {"summary": e["summary"], **({"description": e["note"]} if e["note"] else {}), "value": e["body"]}
                                for e in documented}
        paths[detail["path"]] = {"post": {
            "operationId": "task_" + stem, "summary": detail["name"], "description": detail.get("description", ""),
            "tags": [c["group"]],
            "parameters": [{"name": "Idempotency-Key", "in": "header", "schema": {"type": "string"}}],
            "requestBody": {"required": True, "content": {"application/json": body}},
            "responses": {"200": {"description": c["success"], "content": {"application/json": {"schema": ref("response")}}},
                          "default": {"description": c["error"], "content": {"application/json": {"schema": ref("error")}}}},
        }}
        # Preserve published billing metadata without interpreting a base tier
        # as the quote for every platform/parameter combination.
        paths[detail["path"]]["post"]["x-aisa-task"] = {
            key: copy.deepcopy(detail[key]) for key in ("version", "status", "strategy", "billing", "pricing") if key in detail
        }
        if detail.get("execution_mode") == "async":
            lifecycle = detail["async"]
            submit = paths[detail["path"]]["post"]
            submit["x-aisa-task"]["execution_mode"] = "async"
            submit["parameters"][0].update(name=lifecycle["idempotency_header"], required=True)
            job = submit["responses"].pop("200")
            submit["responses"][str(lifecycle["submit_status"])] = {
                **job, "description": c["accepted"], "headers": {
                    lifecycle["poll_location_header"]: {"schema": {"type": "string", "format": "uri-reference"}},
                    lifecycle["poll_interval_header"]: {"schema": {"type": "integer"}},
                },
            }
            paths[lifecycle["get_path"]] = {"get": {
                "operationId": "getJob_" + stem, "summary": c["job"], "tags": [c["group"]],
                "parameters": [{"name": "job_id", "in": "path", "required": True, "schema": {"type": "string"}}],
                "responses": {"200": {**job, "description": c["job"]}, "default": submit["responses"]["default"]},
            }}
    result = {"openapi": "3.1.0", "info": {"title": "AIsa Tasks", "version": "1"}, "servers": [{"url": api}],
              "security": [{"bearer": []}], "components": {"schemas": schemas, "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}}, "paths": paths}
    if release is not None:
        result["info"]["x-aisa-runtime-release"] = {key: release[key] for key in
            ("artifact_revision", "compiler_revision", "source_digest", "generation")}
    from openapi_spec_validator import validate as validate_openapi
    validate_openapi(result)
    return result


def page_path(language: str, name: str) -> str:
    return ("zh/" if language == "zh" else "") + "tasks/" + name


def slug(task_id: str) -> str:
    return task_id.replace(".", "-")


def examples_markdown(detail: dict, language: str) -> str:
    documented = examples(detail)
    if not documented:
        return ""
    c = COPY[language]
    parts = [f'## {c["examples"]}\n\n{c["examples_intro"]}\n']
    for e in documented:
        text = json.dumps(e["body"], indent=2, ensure_ascii=False)
        if "```" in text:
            raise ValueError(f'{detail["task_id"]}: example {e["name"]} cannot be fenced')
        line = f'**{safe(e["summary"])}**' + (f'. {safe(e["note"])}' if e["note"] else "")
        parts.append(f"{line}\n\n```json\n{text}\n```\n")
    return "\n".join(parts) + "\n"


def task_page(detail: dict, language: str) -> str:
    c = COPY[language]
    front = f'---\nopenapi: "{page_path(language, "openapi.json")} POST {detail["path"]}"\ntitle: {json.dumps(detail["name"], ensure_ascii=False)}\n---\n'
    flow = ""
    if detail.get("execution_mode") == "async":
        lifecycle = detail["async"]
        poll_path = lifecycle["get_path"].replace("{job_id}", "${JOB_ID}")
        flow = c["async_flow"].format(path=detail["path"], **lifecycle)
        flow += f'\n```bash\ncurl -H "Authorization: Bearer $AISA_API_KEY" "${{AISA_API_BASE}}{poll_path}"\n```\n\n'
    return front + f'\n{flow}{c["contract"]}\n\n' + examples_markdown(detail, language) + f'## {c["billing"]}\n\n' + pricing_markdown(detail, language) + "\n" + c["price"] + "\n\n" + c["retry"] + "\n"


# The overview's example call uses the first of these Tasks that has a
# documented example, else the first synchronous Task that has one.
QUICKSTART_TASKS = ("company.enrich", "social.get_profile")


def quickstart(tasks: list[dict], language: str) -> str:
    """How to call any Task, with one runnable request when the release documents one."""
    c = COPY[language]
    details = [task[language] for task in tasks if task[language].get("execution_mode") != "async"]
    rank = {task_id: i for i, task_id in enumerate(QUICKSTART_TASKS)}
    details.sort(key=lambda d: (rank.get(d["task_id"], len(rank)), d["task_id"]))
    parts = [c["how"]]
    for d in details:
        documented = examples(d)
        if not documented:
            continue
        body = json.dumps(documented[0]["body"], ensure_ascii=False).replace("'", "'\\''")
        if "```" in body:
            raise ValueError(f'{d["task_id"]}: example cannot be fenced')
        parts.append(c["how_example"].format(task_id=d["task_id"], summary=safe(documented[0]["summary"])) + "\n")
        parts.append(f'```bash\ncurl -X POST "${{AISA_API_BASE}}{d["path"]}" \\\n'
                     f'  -H "Authorization: Bearer $AISA_API_KEY" \\\n'
                     f'  -H "Content-Type: application/json" \\\n'
                     f'  -H "Idempotency-Key: my-first-task-001" \\\n'
                     f"  -d '{body}'\n```\n")
        break
    parts.append(c["how_more"] + "\n")
    return "\n".join(parts)


def overview(tasks: list[dict], language: str) -> str:
    c = COPY[language]
    lines = ["---", "title: " + json.dumps(c["group"], ensure_ascii=False), "sidebarTitle: " + json.dumps(c["overview"], ensure_ascii=False), "---", "", c["intro"], "", quickstart(tasks, language), f'## {c["list"]}', "", f'| {c["task"]} | {c["description"]} |', '| --- | --- |']
    for task in tasks:
        d = task[language]
        name = re.sub(r"[\r\n]+", " ", d["name"])
        lines.append(f'| [`{d["task_id"]}`](/{page_path(language, slug(d["task_id"]))}) | {safe(name)} |')
    return "\n".join(lines) + "\n"


def rendered_files(tasks: list[dict], api: str, release=None) -> dict[str, str]:
    files = {}
    if release is not None:
        identity = {key: release[key] for key in ("artifact_revision", "compiler_revision", "source_digest", "generation")}
        files["docs/task-runtime.json"] = json.dumps({"schema_version": 1, "api_origin": api, **identity}, indent=2, sort_keys=True) + "\n"
    for language in LANGUAGES:
        if tasks:
            files[page_path(language, "openapi.json")] = json.dumps(openapi(tasks, language, api, release), indent=2, ensure_ascii=False) + "\n"
            files[page_path(language, "overview.mdx")] = overview(tasks, language)
            for task in tasks:
                detail = task[language]
                files[page_path(language, slug(detail["task_id"]) + ".mdx")] = task_page(detail, language)
    return files


def write(root: Path, tasks: list[dict], api: str, release=None) -> None:
    # Render/validate everything before touching the saved publication.
    files = rendered_files(tasks, api, release)
    docs = json.loads((root / "docs.json").read_text())
    for entry in docs["navigation"]["languages"]:
        language = entry["language"]
        if language not in LANGUAGES:
            continue
        c = COPY[language]
        tab = next(t for t in entry["tabs"] if t["tab"] == c["tab"])
        groups = [g for g in tab["groups"] if g.get("group") != c["group"]]
        # With an "AIsa APIs" group (openapi/nav-groups.json), Tasks is its
        # first subgroup; without one, Tasks is a top-level group after Overview.
        home = next((g for g in groups if g.get("group") == c["home"]), None)
        if home is not None:
            home["pages"] = [p for p in home["pages"] if not (isinstance(p, dict) and p.get("group") == c["group"])]
        if tasks:
            by_domain = {}
            domain_labels = {}
            for task in tasks:
                d = task[language]
                domain = nav_domain(d)
                entry_bucket = by_domain.setdefault(domain, {"direct": [], "platforms": {}, "platform_labels": {}})
                page = page_path(language, slug(d["task_id"]))
                parts = d["task_id"].split(".")
                if len(parts) == 3:
                    platform = parts[1]
                    entry_bucket["platforms"].setdefault(platform, []).append(page)
                    if platform not in entry_bucket["platform_labels"]:
                        entry_bucket["platform_labels"][platform] = platform_label(platform, language, d)
                else:
                    entry_bucket["direct"].append(page)
                label = d.get("domain_label") if domain == d["domain"] else None
                if isinstance(label, str) and label.strip() and domain not in domain_labels:
                    domain_labels[domain] = label.strip()
            domain_groups = []
            for domain, bucket in sorted(by_domain.items()):
                pages = list(bucket["direct"])
                for platform, platform_pages in sorted(bucket["platforms"].items()):
                    pages.append({"group": bucket["platform_labels"][platform], "pages": platform_pages})
                domain_groups.append({"group": domain_labels.get(domain) or c.get(domain, domain.title()), "pages": pages})
            pages = [page_path(language, "overview")] + domain_groups
            if home is not None:
                home["pages"].insert(0, {"group": c["group"], "pages": pages})
            else:
                at = next((i + 1 for i, g in enumerate(groups) if g.get("group") == c["overview"]), 0)
                groups.insert(at, {"group": c["group"], "icon": "list-check", "pages": pages})
        tab["groups"] = groups
    for language in LANGUAGES:
        folder = root / page_path(language, "")
        if folder.exists():
            shutil.rmtree(folder)
    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    (root / "docs.json").write_text(json.dumps(docs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def validate_publication(root: Path, api="https://api.aisa.one") -> set[str]:
    """Validate Task page bindings before the existing formal publisher exports."""
    if not (root / "docs.json").exists() and not any((root / page_path(lang, "")).exists() for lang in LANGUAGES):
        return set()  # Historical API-only fixtures have no site navigation.
    from openapi_spec_validator import validate as validate_openapi
    pages = set()
    paths_by_language = []
    sources = []
    for language in LANGUAGES:
        folder = root / page_path(language, "")
        if not folder.exists():
            paths_by_language.append(set())
            continue
        document = json.loads((folder / "openapi.json").read_text())
        sources.append((document.get("servers"), document.get("info", {}).get("x-aisa-runtime-release")))
        validate_openapi(document)
        expected = {"overview.mdx", "openapi.json"}
        paths = set(document["paths"])
        allowed = (api,) if api else ("https://api.aisa.one", "https://dev-api.aisa.one")
        if not paths or document.get("servers") not in [[{"url": origin}] for origin in allowed]:
            raise ValueError("Task publication requires a nonempty contract from the selected API")
        for path, methods in document["paths"].items():
            if path.endswith("/jobs/{job_id}"):
                submit_path = path.removesuffix("/jobs/{job_id}")
                task = document["paths"].get(submit_path, {}).get("post", {}).get("x-aisa-task", {})
                if set(methods) != {"get"} or task.get("execution_mode") != "async":
                    raise ValueError("Invalid Task polling operation in publication")
                continue
            task_id = path.removeprefix("/v1/tasks/")
            if path != "/v1/tasks/" + task_id or not TASK_ID_RE.fullmatch(task_id) or set(methods) != {"post"}:
                raise ValueError("Invalid Task operation in publication")
            if methods["post"].get("x-aisa-task", {}).get("execution_mode") == "async" and path + "/jobs/{job_id}" not in paths:
                raise ValueError("Missing Task polling operation in publication")
            name = slug(task_id) + ".mdx"
            expected.add(name)
            binding = f'openapi: "{page_path(language, "openapi.json")} POST {path}"'
            if binding not in (folder / name).read_text().splitlines():
                raise ValueError("Task page does not bind its published operation")
        if {p.name for p in folder.iterdir()} != expected:
            raise ValueError("Task publication contains missing or stale files")
        pages.update(page_path(language, name.removesuffix(".mdx")) for name in expected if name.endswith(".mdx"))
        paths_by_language.append(paths)
    if paths_by_language[0] != paths_by_language[1]:
        raise ValueError("Task languages publish different operations")
    if sources and any(source != sources[0] for source in sources):
        raise ValueError("Task languages use different Runtime releases")
    from publication_surface import navigation_pages
    docs = json.loads((root / "docs.json").read_text())
    task_nav = [p for p in navigation_pages(docs) if p.startswith(("tasks/", "zh/tasks/"))]
    if len(task_nav) != len(set(task_nav)) or set(task_nav) != pages:
        raise ValueError("Task navigation differs from its verified pages")
    return pages


def validate_release_publication(root: Path, facts: Path, receipt: dict) -> None:
    """The formal publisher must render Tasks from its exact Raw API release."""
    path = facts / TASK_CATALOG
    if not path.exists() and not any((root / p).exists() for p in ("docs/task-runtime.json", "tasks", "zh/tasks")):
        return  # Historical releases before the Task role remain readable.
    tasks = release_tasks(saved_task_catalog(facts, receipt))
    validate_publication(root)
    files = rendered_files(tasks, "https://api.aisa.one", receipt)
    actual = {p.relative_to(root).as_posix() for language in LANGUAGES
              for p in (root / page_path(language, "")).glob("*") if p.is_file()}
    require(actual == set(files) - {"docs/task-runtime.json"},
            "Task publication membership differs from the assessed Runtime release")
    for name, expected in files.items():
        require((root / name).is_file() and (root / name).read_text() == expected,
                "Task publication differs from the assessed Runtime release")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="https://api.aisa.one", choices=("https://api.aisa.one", "https://dev-api.aisa.one"))
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--runtime-input-dir", type=Path, help="Reuse the publisher's verified immutable Runtime acquisition")
    args = parser.parse_args()
    tasks, release = acquired_tasks(args.runtime_input_dir) if args.runtime_input_dir else acquire(args.api)
    write(args.root, tasks, args.api, release)
    print(f"Rendered {len(tasks)} Tasks from Runtime release {release['artifact_revision']}; no Tasks executed")


if __name__ == "__main__":
    main()
