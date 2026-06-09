from __future__ import annotations

from pathlib import Path
from typing import Any
import json
from langchain_core.tools import tool


class ShoppingDataStore:
    """Student scaffold for mock-data lookup."""

    def __init__(self, json_path: Path) -> None:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            
        self.metadata = data.get("metadata", {})
        self.customers = data.get("customers", [])
        self.orders = data.get("orders", [])
        self.vouchers = data.get("vouchers", [])
        
        # Build indexes
        self.customer_by_id = {c["customer_id"]: c for c in self.customers}
        self.order_by_id = {str(o["order_id"]): o for o in self.orders}
        
        self.orders_by_customer_id = {}
        for o in self.orders:
            cust_id = o["customer_id"]
            if cust_id not in self.orders_by_customer_id:
                self.orders_by_customer_id[cust_id] = []
            self.orders_by_customer_id[cust_id].append(o)
            
        for cust_id in self.orders_by_customer_id:
            self.orders_by_customer_id[cust_id].sort(key=lambda x: x.get("created_at", ""), reverse=True)
            
        self.vouchers_by_customer_id = {}
        for v in self.vouchers:
            cust_id = v["customer_id"]
            if cust_id not in self.vouchers_by_customer_id:
                self.vouchers_by_customer_id[cust_id] = []
            self.vouchers_by_customer_id[cust_id].append(v)

    def get_customer_by_id(self, customer_id: str) -> dict[str, Any]:
        cust = self.customer_by_id.get(customer_id)
        if cust:
            return {"status": "ok", "customer": cust}
        return {"status": "not_found", "customer_id": customer_id}

    def get_orders_by_customer_id(self, customer_id: str, limit: int = 10) -> dict[str, Any]:
        if customer_id not in self.customer_by_id:
            return {"status": "not_found", "customer_id": customer_id}
        orders = self.orders_by_customer_id.get(customer_id, [])
        return {"status": "ok", "orders": orders[:limit]}

    def get_order_detail_by_order_id(self, order_id: str) -> dict[str, Any]:
        order = self.order_by_id.get(str(order_id))
        if order:
            return {"status": "ok", "order": order}
        return {"status": "not_found", "order_id": order_id}

    def get_vouchers_by_customer_id(
        self,
        customer_id: str,
        only_active: bool = False,
    ) -> dict[str, Any]:
        if customer_id not in self.customer_by_id:
            return {"status": "not_found", "customer_id": customer_id}
        vouchers = self.vouchers_by_customer_id.get(customer_id, [])
        if only_active:
            vouchers = [v for v in vouchers if v.get("status") == "active"]
        return {"status": "ok", "vouchers": vouchers}


def build_data_tools(store: ShoppingDataStore) -> list:
    @tool
    def get_customer_by_id(customer_id: str) -> str:
        """Tra cứu thông tin chi tiết của khách hàng qua mã khách hàng (ví dụ: 'C001').
        Trả về thông tin hạng thành viên (tier), quota voucher, và thông tin liên hệ.
        """
        return json.dumps(store.get_customer_by_id(customer_id), ensure_ascii=False)

    @tool
    def get_orders_by_customer_id(customer_id: str) -> str:
        """Lấy danh sách các đơn hàng gần nhất của một khách hàng qua mã khách hàng (ví dụ: 'C001')."""
        return json.dumps(store.get_orders_by_customer_id(customer_id), ensure_ascii=False)

    @tool
    def get_order_detail_by_order_id(order_id: str) -> str:
        """Tra cứu thông tin chi tiết của một đơn hàng cụ thể qua mã đơn hàng (ví dụ: '1971').
        Trả về trạng thái giao hàng, ngày giao dự kiến, hạn trả hàng, danh sách sản phẩm,...
        """
        return json.dumps(store.get_order_detail_by_order_id(order_id), ensure_ascii=False)

    @tool
    def get_vouchers_by_customer_id(customer_id: str) -> str:
        """Tra cứu danh sách các voucher hiện có của khách hàng (ví dụ: 'C001')."""
        return json.dumps(store.get_vouchers_by_customer_id(customer_id), ensure_ascii=False)

    return [
        get_customer_by_id,
        get_orders_by_customer_id,
        get_order_detail_by_order_id,
        get_vouchers_by_customer_id,
    ]




