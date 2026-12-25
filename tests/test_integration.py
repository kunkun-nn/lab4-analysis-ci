"""One end-to-end integration test across the main modules."""

from __future__ import annotations

import unittest
from datetime import timedelta

from shike import App, seed_demo
from shike.models import OrderStatus, utc_now


class IntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.app = App(":memory:")
        self.ids = seed_demo(self.app)

    def tearDown(self) -> None:
        self.app.close()

    def test_order_lifecycle_across_catalog_cart_order_payment_delivery_stats(self) -> None:
        customer = self.ids["customer"]
        merchant = self.ids["merchant"]
        admin = self.ids["admin"]
        rider = self.ids["rider"]
        address = self.ids["address"]
        spec = self.ids["specs"][0]

        # 1. catalog: customer can find the dish within delivery range
        found = self.app.catalog.search_for_customer(customer, address, keyword="煲仔")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["shop"].shop_id, self.ids["shop"])

        # 2. cart -> order -> payment
        self.app.cart.add_item(customer, spec, 1)
        order = self.app.orders.create_order(customer, address, "INTEGRATION-1", "少辣")
        self.assertEqual(order.status, OrderStatus.PENDING_PAYMENT)
        order = self.app.orders.pay_order(order.order_id)
        self.assertEqual(order.status, OrderStatus.PENDING_ACCEPT)

        # 3. merchant accepts and prepares
        order = self.app.orders.merchant_accept(merchant, order.order_id)
        self.assertEqual(order.status, OrderStatus.PREPARING)
        order = self.app.orders.merchant_ready(merchant, order.order_id)
        self.assertEqual(order.status, OrderStatus.READY_FOR_DELIVERY)

        # 4. dispatch -> pickup -> deliver
        task = self.app.delivery.dispatch(admin, order.order_id)
        self.assertEqual(task.rider_id, rider)
        self.app.delivery.pickup(rider, task.task_id)
        self.app.delivery.deliver(rider, task.task_id)
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.DELIVERED)

        # 5. auto complete, stats and audit
        self.app.orders.auto_complete(now=utc_now() + timedelta(minutes=31))
        self.assertEqual(self.app.orders.get(order.order_id).status, OrderStatus.COMPLETED)
        stats = self.app.stats.merchant(merchant, self.ids["shop"])
        self.assertGreater(stats.revenue, 0)
        logs = self.app.audit.list_logs(admin, 100)
        actions = {log.action for log in logs}
        self.assertIn("ORDER_CREATE", actions)
        self.assertIn("ORDER_ACCEPT", actions)
        self.assertIn("DELIVERY_DONE", actions)
        self.assertIn("ORDER_AUTO_COMPLETE", actions)


if __name__ == "__main__":
    unittest.main(verbosity=2)
