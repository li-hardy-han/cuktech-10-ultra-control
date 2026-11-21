# 第三方组件与素材说明

本项目自身代码以 MIT 许可发布（见 `LICENSE`）。以下部分来自第三方，各自遵循其原许可。

## 1. 协议实现（代码）

`src/cuktech_ble/protocol.py`、`src/cuktech_ble/controller.py`、`state.py`、
`state_protocol_v2.py` 派生自：

- **kairui1108/cuktech-ble-ha** — <https://github.com/kairui1108/cuktech-ble-ha>
- 许可：MIT License，Copyright (c) 2024 CUKTECH Charger HA Integration
- 本项目的改动：Windows（bleak / WinRT）后端适配；命令通道串行锁（`_cmd_lock`）；
  等 ACK 时跳过设备穿插帧；`get_properties` 由并发改串行；开机自动开启蓝牙无线电；
  端口数据解码与界面层。

MIT 许可全文见 <https://github.com/kairui1108/cuktech-ble-ha/blob/main/LICENSE>。

## 2. 运行时依赖（不随仓库分发）

| 组件 | 许可 | 用途 |
| --- | --- | --- |
| bleak | MIT | 跨平台 BLE |
| pywebview | BSD-3-Clause | 原生窗口 + WebView2 承载界面 |
| pystray | LGPL-3.0 | 托盘图标 |
| Pillow | HPND (MIT-CMU) | 图标 / 图片生成 |
| cryptography | Apache-2.0 / BSD-3-Clause | HKDF、HMAC、AES |
| Microsoft Edge WebView2 | 微软最终用户许可 | 渲染界面（系统组件） |

打包成 exe 时这些依赖会一并打进去，请自行核对各许可对再分发的要求
（尤其是 LGPL 的 pystray：若你修改了它，需要公开修改部分）。

## 3. 图像素材

- `assets/_hero_src.png`、`app/ui/charger.png`：酷态科 10 号 Ultra 的**产品照片**，
  来自公开宣传素材，仅用于界面展示。版权归原权利人所有，本项目不作商业用途。
- `assets/_mi_src.png` 及由其生成的 `assets/cuktech.ico`、`assets/cuktech.png`、
  `assets/_icon_sheet.png`：**仿制示意图标**（深色圆角方块 + 白色 M），
  只是为了让界面看着熟悉，与米家 / 小米官方图标无关联，也未使用其原始文件。

> 若你是上述素材的权利人并希望移除，请提 issue，会立即删除相关文件。

## 4. 商标

「酷态科」/「CUKTECH」是酷态科（CUKTECH）的商标；「米家」/「小米」/「MI」
是小米科技有限责任公司的商标。本项目为第三方非官方作品，与上述公司无任何关联、
未获授权或背书，相关名称仅用于说明兼容性与使用场景（合理使用）。
