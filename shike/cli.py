"""Command-line interface and scripted demo.

Examples:
    python -m shike seed --reset
    python -m shike catalog --customer-id 1
    python -m shike demo
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from dataclasses import asdict
from datetime import timedelta

from .app import App
from .models import utc_now
from .seed import DEMO_PASSWORD, seed_demo


def _json(data: object) -> str:
    def default(value: object) -> str:
        if hasattr(value, "value"):
            return str(value.value)
        return str(value)

    return json.dumps(data, ensure_ascii=False, default=default, indent=2)


def _print_orders(orders: list) -> None:
    if not orders:
        print("（无订单）")
        return
    print(f"{'ID':>4}  {'订单号':<26} {'状态':<20} {'金额':>8}  店铺")
    for order in orders:
        print(f"{order.order_id:>4}  {order.order_no:<26} {order.status.value:<20} "
              f"{order.amount:>8}  {order.shop_id}")


def _print_tasks(tasks: list) -> None:
    if not tasks:
        print("（无配送任务）")
        return
    for task in tasks:
        print(f"任务 {task.task_id} {task.task_no} 订单 {task.order_id} "
              f"状态 {task.status.value} 骑手 {task.rider_id}")


def _open(args: argparse.Namespace) -> App:
    return App(args.db)


def cmd_seed(args: argparse.Namespace) -> int:
    app = App(args.db, reset=args.reset)
    try:
        ids = seed_demo(app)
        print("演示数据已就绪：")
        print(_json(ids))
        print(f"演示密码：{DEMO_PASSWORD}")
        return 0
    finally:
        app.close()


def cmd_login(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        user = app.auth.login(args.phone, args.password)
        print(f"登录成功：ID={user.user_id} 角色={user.role.value} 姓名={user.name}")
        return 0
    finally:
        app.close()


def cmd_catalog(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        rows = app.catalog.search_for_customer(
            args.customer_id, args.address_id, args.keyword or "", args.category or "",
            args.max_price,
        )
        if not rows:
            print("没有找到符合条件的菜品")
            return 0
        for row in rows:
            print(f"[{row['dish_id']}] {row['name']:<12} ¥{row['min_price']:<6} "
                  f"{row['shop_name']} {row['distance_km']}km {row['category']}")
        return 0
    finally:
        app.close()


def cmd_cart_add(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        app.cart.add_item(args.customer_id, args.spec_id, args.qty)
        items = app.cart.view(args.customer_id)
        print(f"购物车共 {len(items)} 项，合计 ¥{app.cart.total(args.customer_id)}")
        return 0
    finally:
        app.close()


def cmd_cart_view(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        items = app.cart.view(args.customer_id)
        for item in items:
            print(f"{item.dish_name}/{item.spec_name} × {item.quantity} "
                  f"¥{item.unit_price} 小计 ¥{item.unit_price * item.quantity}")
        print(f"合计 ¥{app.cart.total(args.customer_id)}")
        return 0
    finally:
        app.close()


def cmd_cart_clear(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        app.cart.clear(args.customer_id)
        print("购物车已清空")
        return 0
    finally:
        app.close()


def cmd_order_create(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        request_id = args.request_id or f"CLI-{uuid.uuid4().hex}"
        order = app.orders.create_order(args.customer_id, args.address_id,
                                        request_id, args.note or "")
        print(f"订单已创建：{order.order_no} ID={order.order_id} "
              f"金额=¥{order.amount} 状态={order.status.value}")
        print(f"请求号：{request_id}")
        return 0
    finally:
        app.close()


def cmd_order_pay(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        order = app.orders.pay_order(args.order_id)
        print(f"支付成功：{order.order_no} 状态={order.status.value}")
        return 0
    finally:
        app.close()


def cmd_order_status(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        order = app.orders.get(args.order_id)
        print(_json(asdict(order)))
        return 0
    finally:
        app.close()


def cmd_order_cancel(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        order = app.orders.customer_cancel(args.customer_id, args.order_id, args.reason)
        print(f"取消/退款已提交：{order.order_no} 状态={order.status.value}")
        return 0
    finally:
        app.close()


def cmd_merchant_orders(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        _print_orders(app.orders.shop_orders(args.merchant_id, args.shop_id))
        return 0
    finally:
        app.close()


def cmd_merchant_accept(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        order = app.orders.merchant_accept(args.merchant_id, args.order_id)
        print(f"已接单：{order.order_no} 状态={order.status.value}")
        return 0
    finally:
        app.close()


def cmd_merchant_reject(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        order = app.orders.merchant_reject(args.merchant_id, args.order_id, args.reason)
        print(f"已拒单并进入退款：{order.order_no} 状态={order.status.value}")
        return 0
    finally:
        app.close()


def cmd_merchant_ready(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        order = app.orders.merchant_ready(args.merchant_id, args.order_id)
        print(f"制作完成：{order.order_no} 状态={order.status.value}")
        return 0
    finally:
        app.close()


def cmd_dispatch(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        task = app.delivery.dispatch(args.admin_id, args.order_id)
        print(f"已派单：任务 {task.task_id} 骑手 {task.rider_id} 状态 {task.status.value}")
        return 0
    finally:
        app.close()


def cmd_rider_tasks(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        _print_tasks(app.delivery.rider_tasks(args.rider_id))
        return 0
    finally:
        app.close()


def cmd_rider_pickup(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        task = app.delivery.pickup(args.rider_id, args.task_id)
        print(f"已取餐：任务 {task.task_id} 状态 {task.status.value}")
        return 0
    finally:
        app.close()


def cmd_rider_deliver(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        task = app.delivery.deliver(args.rider_id, args.task_id)
        print(f"已送达：任务 {task.task_id} 状态 {task.status.value}")
        return 0
    finally:
        app.close()


def cmd_rider_exception(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        task = app.delivery.report_exception(args.rider_id, args.task_id,
                                              args.reason, args.note or "")
        print(f"异常已上报：任务 {task.task_id} 状态 {task.status.value}")
        return 0
    finally:
        app.close()


def cmd_reassign(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        task = app.delivery.reassign(args.admin_id, args.task_id)
        if task is None:
            print("改派失败，已转退款")
        else:
            print(f"已改派：新任务 {task.task_id} 骑手 {task.rider_id}")
        return 0
    finally:
        app.close()


def cmd_refund_callback(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        refund = app.refunds.callback(args.refund_no, args.success)
        print(f"退款回调处理完成：{refund.refund_no} 状态={refund.status.value}")
        return 0
    finally:
        app.close()


def cmd_stats_merchant(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        stats = app.stats.merchant(args.merchant_id, args.shop_id)
        print(_json(asdict(stats)))
        return 0
    finally:
        app.close()


def cmd_stats_admin(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        print(_json(asdict(app.stats.admin(args.admin_id))))
        return 0
    finally:
        app.close()


def cmd_logs(args: argparse.Namespace) -> int:
    app = _open(args)
    try:
        for log in app.audit.list_logs(args.admin_id, args.limit):
            print(f"{log.log_id:>4} {log.created_at} {log.role:<10} {log.action:<20} "
                  f"{log.object_type}:{log.object_id} {log.before_value}->{log.after_value}")
        return 0
    finally:
        app.close()


def cmd_demo(args: argparse.Namespace) -> int:
    db_path = args.db
    app = App(db_path, reset=True)
    try:
        ids = seed_demo(app)
        print("=== 1. 初始化演示数据 ===")
        print(_json(ids))
        customer, merchant, rider, admin = ids["customer"], ids["merchant"], ids["rider"], ids["admin"]
        address, shop = ids["address"], ids["shop"]
        spec1, spec2 = ids["specs"][0], ids["specs"][1]
        rider2 = ids["rider2"]

        print("\n=== 2. 顾客浏览并加购 ===")
        dishes = app.catalog.search_for_customer(customer, address, keyword="煲仔")
        for dish in dishes:
            print(f"{dish['name']} ¥{dish['min_price']} {dish['shop_name']} {dish['distance_km']}km")
        app.cart.add_item(customer, spec1, 1)
        app.cart.add_item(customer, spec2, 1)
        print(f"购物车合计 ¥{app.cart.total(customer)}")

        print("\n=== 3. 下单与重复请求 ===")
        request_id = "DEMO-REQUEST-001"
        order = app.orders.create_order(customer, address, request_id, "少辣")
        same = app.orders.create_order(customer, address, request_id, "少辣")
        print(f"订单 {order.order_no} 状态={order.status.value} 金额=¥{order.amount}")
        print(f"同一请求号再次提交：订单 ID={same.order_id}（幂等）")

        print("\n=== 4. 支付、接单、制作、派单、配送、完成 ===")
        app.orders.pay_order(order.order_id)
        print("支付回调：订单进入待接单")
        order = app.orders.merchant_accept(merchant, order.order_id)
        print(f"商家接单：{order.status.value}")
        order = app.orders.merchant_ready(merchant, order.order_id)
        print(f"制作完成：{order.status.value}")
        task = app.delivery.dispatch(admin, order.order_id)
        print(f"平台派单：任务 {task.task_id} 骑手 {task.rider_id}")
        app.delivery.pickup(rider, task.task_id)
        print("骑手取餐")
        app.delivery.deliver(rider, task.task_id)
        print("骑手送达")
        completed = app.orders.auto_complete(now=utc_now() + timedelta(minutes=31))
        print(f"自动完成订单数：{completed}")

        print("\n=== 5. 售罄、拒单与退款 ===")
        app.catalog.change_stock(merchant, ids["specs"][2], 0)
        print("商家将香菇滑鸡饭库存改为 0（售罄）")
        app.cart.add_item(customer, spec1, 1)
        order2 = app.orders.create_order(customer, address, "DEMO-REQUEST-002", "")
        app.orders.pay_order(order2.order_id)
        order2 = app.orders.merchant_reject(merchant, order2.order_id, "食材售罄")
        refund = app.store.get_active_refund(order2.order_id)
        if refund is None:
            raise RuntimeError("拒单后未生成退款单")
        app.refunds.callback(refund.refund_no, True)
        print(f"拒单后订单状态：{app.orders.get(order2.order_id).status.value}")

        print("\n=== 6. 配送异常、改派、退款 ===")
        app.catalog.change_stock(merchant, ids["specs"][2], 30)
        app.cart.add_item(customer, spec1, 1)
        order3 = app.orders.create_order(customer, address, "DEMO-REQUEST-003", "")
        app.orders.pay_order(order3.order_id)
        app.orders.merchant_accept(merchant, order3.order_id)
        app.orders.merchant_ready(merchant, order3.order_id)
        task3 = app.delivery.dispatch(admin, order3.order_id)
        app.delivery.pickup(rider, task3.task_id)
        app.delivery.report_exception(rider, task3.task_id, "联系不上顾客", "电话无人接听")
        new_task = app.delivery.reassign(admin, task3.task_id)
        print(f"改派结果：{new_task.task_id if new_task else '转退款'}")
        if new_task:
            app.delivery.pickup(rider2, new_task.task_id)
            app.delivery.deliver(rider2, new_task.task_id)
            app.orders.auto_complete(now=utc_now() + timedelta(minutes=31))
        print(f"订单 3 最终状态：{app.orders.get(order3.order_id).status.value}")

        print("\n=== 7. 统计与审计 ===")
        print(_json(asdict(app.stats.merchant(merchant, shop))))
        print(_json(asdict(app.stats.admin(admin))))
        print("最近日志：")
        for log in app.audit.list_logs(admin, 8):
            print(f"  {log.action:<20} {log.object_type}:{log.object_id} {log.before_value}->{log.after_value}")
        return 0
    finally:
        app.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="shike", description="食刻外卖课程设计 CLI")
    parser.add_argument("--db", default="shike.db", help="SQLite 数据库路径")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("seed", help="创建演示数据")
    p.add_argument("--reset", action="store_true", help="删除已有数据库后重建")
    p.set_defaults(func=cmd_seed)

    p = sub.add_parser("demo", help="运行完整演示流程")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("login", help="登录")
    p.add_argument("--phone", required=True)
    p.add_argument("--password", required=True)
    p.set_defaults(func=cmd_login)

    p = sub.add_parser("catalog", help="顾客查询菜品")
    p.add_argument("--customer-id", type=int, required=True)
    p.add_argument("--address-id", type=int)
    p.add_argument("--keyword")
    p.add_argument("--category")
    p.add_argument("--max-price")
    p.set_defaults(func=cmd_catalog)

    p = sub.add_parser("cart-add", help="加入购物车")
    p.add_argument("--customer-id", type=int, required=True)
    p.add_argument("--spec-id", type=int, required=True)
    p.add_argument("--qty", type=int, default=1)
    p.set_defaults(func=cmd_cart_add)

    p = sub.add_parser("cart-view", help="查看购物车")
    p.add_argument("--customer-id", type=int, required=True)
    p.set_defaults(func=cmd_cart_view)

    p = sub.add_parser("cart-clear", help="清空购物车")
    p.add_argument("--customer-id", type=int, required=True)
    p.set_defaults(func=cmd_cart_clear)

    p = sub.add_parser("order-create", help="创建订单")
    p.add_argument("--customer-id", type=int, required=True)
    p.add_argument("--address-id", type=int, required=True)
    p.add_argument("--request-id")
    p.add_argument("--note")
    p.set_defaults(func=cmd_order_create)

    p = sub.add_parser("order-pay", help="支付订单")
    p.add_argument("--order-id", type=int, required=True)
    p.set_defaults(func=cmd_order_pay)

    p = sub.add_parser("order-status", help="查看订单")
    p.add_argument("--order-id", type=int, required=True)
    p.set_defaults(func=cmd_order_status)

    p = sub.add_parser("order-cancel", help="顾客取消订单")
    p.add_argument("--customer-id", type=int, required=True)
    p.add_argument("--order-id", type=int, required=True)
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_order_cancel)

    p = sub.add_parser("merchant-orders", help="商家订单列表")
    p.add_argument("--merchant-id", type=int, required=True)
    p.add_argument("--shop-id", type=int, required=True)
    p.set_defaults(func=cmd_merchant_orders)

    p = sub.add_parser("merchant-accept", help="商家接单")
    p.add_argument("--merchant-id", type=int, required=True)
    p.add_argument("--order-id", type=int, required=True)
    p.set_defaults(func=cmd_merchant_accept)

    p = sub.add_parser("merchant-reject", help="商家拒单")
    p.add_argument("--merchant-id", type=int, required=True)
    p.add_argument("--order-id", type=int, required=True)
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_merchant_reject)

    p = sub.add_parser("merchant-ready", help="商家制作完成")
    p.add_argument("--merchant-id", type=int, required=True)
    p.add_argument("--order-id", type=int, required=True)
    p.set_defaults(func=cmd_merchant_ready)

    p = sub.add_parser("dispatch", help="平台派单")
    p.add_argument("--admin-id", type=int, required=True)
    p.add_argument("--order-id", type=int, required=True)
    p.set_defaults(func=cmd_dispatch)

    p = sub.add_parser("rider-tasks", help="骑手任务")
    p.add_argument("--rider-id", type=int, required=True)
    p.set_defaults(func=cmd_rider_tasks)

    p = sub.add_parser("rider-pickup", help="骑手取餐")
    p.add_argument("--rider-id", type=int, required=True)
    p.add_argument("--task-id", type=int, required=True)
    p.set_defaults(func=cmd_rider_pickup)

    p = sub.add_parser("rider-deliver", help="骑手送达")
    p.add_argument("--rider-id", type=int, required=True)
    p.add_argument("--task-id", type=int, required=True)
    p.set_defaults(func=cmd_rider_deliver)

    p = sub.add_parser("rider-exception", help="骑手上报异常")
    p.add_argument("--rider-id", type=int, required=True)
    p.add_argument("--task-id", type=int, required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--note")
    p.set_defaults(func=cmd_rider_exception)

    p = sub.add_parser("reassign", help="平台改派")
    p.add_argument("--admin-id", type=int, required=True)
    p.add_argument("--task-id", type=int, required=True)
    p.set_defaults(func=cmd_reassign)

    p = sub.add_parser("refund-callback", help="模拟退款回调")
    p.add_argument("--refund-no", required=True)
    p.add_argument("--success", action="store_true", default=True)
    p.set_defaults(func=cmd_refund_callback)

    p = sub.add_parser("stats-merchant", help="商家统计")
    p.add_argument("--merchant-id", type=int, required=True)
    p.add_argument("--shop-id", type=int, required=True)
    p.set_defaults(func=cmd_stats_merchant)

    p = sub.add_parser("stats-admin", help="平台统计")
    p.add_argument("--admin-id", type=int, required=True)
    p.set_defaults(func=cmd_stats_admin)

    p = sub.add_parser("logs", help="审计日志")
    p.add_argument("--admin-id", type=int, required=True)
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(func=cmd_logs)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:  # CLI boundary: show a readable error
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
