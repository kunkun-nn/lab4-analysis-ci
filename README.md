# 食刻外卖（Shike）— 实验三实现

山东大学软件工程课程实验三：把实验二的 UML 设计实现为一个可运行的 Python 程序。

## 运行环境

- Python 3.11+（在 Python 3.14.5 上验证）
- 仅使用标准库，无需安装第三方依赖

## 快速开始

```bash
python -m shike seed --reset       # 初始化演示数据（demo.db）
python -m shike demo               # 运行完整演示：下单、支付、接单、配送、退款、异常
python -m unittest discover -s tests -v
python -m compileall -q shike
```

也可以使用 CLI 分步操作：

```bash
python -m shike login --phone 13800000001 --password demo123
python -m shike catalog --customer-id 1
python -m shike cart-add --customer-id 1 --spec-id 1 --qty 1
python -m shike order-create --customer-id 1 --address-id 1
python -m shike order-pay --order-id 1
python -m shike merchant-accept --merchant-id 2 --order-id 1
python -m shike merchant-ready --merchant-id 2 --order-id 1
python -m shike dispatch --admin-id 4 --order-id 1
python -m shike rider-tasks --rider-id 3
python -m shike rider-pickup --rider-id 3 --task-id 1
python -m shike rider-deliver --rider-id 3 --task-id 1
```

## 目录

```text
shike/
  models.py          领域对象、枚举、状态机
  database.py        SQLite schema 与显式事务
  store.py           数据访问层（唯一约束、库存扣减、统计）
  services/          认证、商品、购物车、订单、支付、退款、配送、统计
  cli.py             命令行入口与演示脚本
  seed.py            演示数据
tests/               10 个 unittest 集成测试
docs/                AI 辅助记录、运行输出、设计说明
```

## 设计要点

- 模块化单体：接入层由 CLI 承担，业务服务按用例拆分，数据访问集中在 `Store`。
- 订单状态机与 UML 状态图一致，所有转换校验 `version`。
- 订单号、请求号、支付流水号唯一；重复提交返回已有订单。
- 下单、扣库存、写订单在同一个 SQLite 事务中；取消/退款回补库存。
- 支付和退款使用 sandbox 适配器，回调幂等。
- 关键操作写 `operation_logs`，领域事件写 `outbox_events`。
