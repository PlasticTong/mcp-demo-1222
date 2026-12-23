# -*- coding: utf-8 -*-
"""
Tencent is pleased to support the open source community by making 蓝鲸智云PaaS平台社区版 (BlueKing PaaS Community
Edition) available.
Copyright (C) 2017-2021 THL A29 Limited, a Tencent company. All rights reserved.
Licensed under the MIT License (the "License"); you may not use this file except in compliance with the License.
You may obtain a copy of the License at
http://opensource.org/licenses/MIT
Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on
an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the License for the
specific language governing permissions and limitations under the License.
"""

import json
import os
from typing import Any, Dict, List, Optional

import requests
from django.conf import settings

from blueapps.core.exceptions import ApiNetworkError, ApiResultError
from blueapps.utils.logger import logger

CMDB_GATEWAY_NAME = "bk-cmdb"
CMDB_GATEWAY_STAGE = "prod"
CMDB_SEARCH_BUSINESS_PATH = "/api/v3/open/biz/search/0"
DEFAULT_BUSINESS_FIELDS = [
    "bk_biz_id",
    "bk_biz_name",
    "bk_biz_maintainer",
    "time_zone",
    "create_time",
]


def get_request_tenant_id(request) -> str:
    """获取调用多租户网关所需的租户 ID。"""
    app_tenant_id = os.getenv("BKPAAS_APP_TENANT_ID", "").strip()
    if app_tenant_id:
        return app_tenant_id
    user_tenant_id = getattr(getattr(request, "user", None), "tenant_id", "") or ""
    if user_tenant_id:
        return user_tenant_id
    return "default"


def build_apigw_url(gateway_name: str, resource_path: str, stage: str = "prod") -> str:
    """按平台注入的 BK_API_URL_TMPL 构造多租户网关接口地址。"""
    tmpl = (getattr(settings, "BK_API_URL_TMPL", "") or os.getenv("BK_API_URL_TMPL", "")).rstrip("/")
    if not tmpl:
        raise ApiResultError("缺少网关地址模板配置 BK_API_URL_TMPL，无法请求蓝鲸网关")
    path = resource_path if resource_path.startswith("/") else f"/{resource_path}"
    return f"{tmpl.format(api_name=gateway_name)}/{stage}{path}"


def call_apigw(
    request,
    gateway_name: str,
    resource_path: str,
    method: str = "POST",
    stage: str = "prod",
    params: Optional[Dict[str, Any]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    timeout: int = 15,
) -> Dict[str, Any]:
    """发起蓝鲸多租户 APIGW 请求，附带应用+用户认证头及租户头。"""
    url = build_apigw_url(gateway_name=gateway_name, resource_path=resource_path, stage=stage)
    auth_payload: Dict[str, str] = {
        "bk_app_code": settings.APP_CODE,
        "bk_app_secret": settings.SECRET_KEY,
    }
    bk_token = request.COOKIES.get("bk_token", "")
    if bk_token:
        auth_payload["bk_token"] = bk_token

    headers = {
        "Content-Type": "application/json",
        "X-Bkapi-Authorization": json.dumps(auth_payload),
        "X-Bk-Tenant-Id": get_request_tenant_id(request),
    }

    try:
        response = requests.request(
            method=method.upper(),
            url=url,
            headers=headers,
            params=params,
            json=json_body,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        logger.exception("请求蓝鲸网关失败 gateway=%s path=%s: %s", gateway_name, resource_path, exc)
        raise ApiNetworkError(f"请求蓝鲸网关 {gateway_name}{resource_path} 网络异常: {exc}")

    try:
        payload = response.json()
    except ValueError:
        logger.error(
            "蓝鲸网关返回非 JSON gateway=%s path=%s status=%s body=%s",
            gateway_name,
            resource_path,
            response.status_code,
            response.text[:300],
        )
        raise ApiResultError(f"蓝鲸网关 {gateway_name} 返回异常（HTTP {response.status_code}）")

    if response.status_code >= 400:
        err_obj = payload.get("error") if isinstance(payload, dict) else None
        err_msg = (
            err_obj.get("message")
            if isinstance(err_obj, dict) and err_obj.get("message")
            else payload.get("message", response.text[:300]) if isinstance(payload, dict) else response.text[:300]
        )
        logger.error(
            "蓝鲸网关返回错误 gateway=%s path=%s status=%s message=%s",
            gateway_name,
            resource_path,
            response.status_code,
            err_msg,
        )
        raise ApiResultError(f"蓝鲸网关调用失败（HTTP {response.status_code}）: {err_msg}")

    if isinstance(payload, dict) and payload.get("result") is False:
        err_msg = payload.get("message") or "未知业务错误"
        logger.error(
            "蓝鲸网关业务失败 gateway=%s path=%s code=%s message=%s",
            gateway_name,
            resource_path,
            payload.get("code"),
            err_msg,
        )
        raise ApiResultError(f"CMDB 接口返回失败（code={payload.get('code')}）: {err_msg}")

    return payload


def search_business(
    request,
    fields: Optional[List[str]] = None,
    start: int = 0,
    limit: int = 50,
) -> Dict[str, Any]:
    """调用 bk-cmdb open_search_business 查询业务列表。"""
    if getattr(settings, "BK_COMPONENT_MOCK", False):
        return {
            "result": True,
            "code": 0,
            "message": "",
            "permission": None,
            "data": {
                "count": 1,
                "info": [
                    {
                        "bk_biz_id": 1,
                        "bk_biz_name": "mock-biz",
                        "bk_biz_maintainer": "admin",
                        "time_zone": "Asia/Shanghai",
                        "create_time": "2026-01-01 00:00:00",
                    }
                ],
            },
        }

    body: Dict[str, Any] = {
        "fields": fields or DEFAULT_BUSINESS_FIELDS,
        "page": {
            "start": start,
            "limit": limit,
            "sort": "bk_biz_id",
        },
    }
    return call_apigw(
        request=request,
        gateway_name=CMDB_GATEWAY_NAME,
        resource_path=CMDB_SEARCH_BUSINESS_PATH,
        method="POST",
        stage=CMDB_GATEWAY_STAGE,
        json_body=body,
    )
