# -*- coding: utf-8 -*-
"""
Tencent is pleased to support the open source community by making 蓝鲸智云PaaS平台社区版 (BlueKing PaaS Community
Edition) available.
Copyright (C) 2017 THL A29 Limited, a Tencent company. All rights reserved.
Licensed under the MIT License (the "License"); you may not use this file except in compliance with the License.
You may obtain a copy of the License at
http://opensource.org/licenses/MIT
Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on
an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the License for the
specific language governing permissions and limitations under the License.
"""

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet, ViewSet

from blueapps.core.exceptions import ApiNetworkError, ApiResultError

from .cmdb_client import get_request_tenant_id, search_business
from .serializers import UserSerializer


class UserViewSet(ReadOnlyModelViewSet):
    """
    用户信息API
    """

    queryset = get_user_model().objects.all()
    serializer_class = UserSerializer


class HealthzViewSet(ViewSet):
    """
    健康探测API
    """

    @action(detail=False, methods=["get"], url_path="healthz")
    def healthz(self, request, *args, **kwargs):
        """
        获取应用健康状态
        """
        return Response({"healthy": True})

    @action(detail=False, methods=["get"], url_path="ping")
    def ping(self, request, *args, **kwargs):
        """
        应用ping 接口
        """
        return Response("pong")


class CMDBViewSet(ViewSet):
    """
    CMDB 网关接口代理 API
    """

    @action(detail=False, methods=["get"], url_path="businesses")
    def businesses(self, request, *args, **kwargs):
        """
        通过 bk-cmdb 网关查询业务列表
        """
        try:
            start = int(request.query_params.get("start", 0))
            limit = int(request.query_params.get("limit", 50))
        except (TypeError, ValueError):
            return Response(
                {"result": False, "code": 400, "message": "start 和 limit 必须为整数", "data": None},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if start < 0 or limit < 1 or limit > 200:
            return Response(
                {"result": False, "code": 400, "message": "start 必须 >= 0，limit 必须在 1 到 200 之间", "data": None},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            resp = search_business(request=request, start=start, limit=limit)
        except (ApiNetworkError, ApiResultError) as exc:
            return Response(
                {
                    "result": False,
                    "code": 502,
                    "message": str(exc),
                    "tenant_id": get_request_tenant_id(request),
                    "data": None,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        data = resp.get("data") or {}
        return Response(
            {
                "result": True,
                "code": 0,
                "message": "ok",
                "tenant_id": get_request_tenant_id(request),
                "data": {
                    "count": data.get("count", 0),
                    "info": data.get("info", []),
                },
            }
        )
