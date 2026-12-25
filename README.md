# 小铆 · 像素机器人桌宠

![小铆挥手、走路与休眠](preview/小铆.gif)

这是一个离线运行的 Linux 桌宠原型。首次启动时，小铆会在主屏右下角挥手，随后在附近散步。再次启动会回到上次放下的位置。动图和静态预览里的草地只是演示背景。运行时，小铆周围是透明的，可以直接看到自己的桌面。

## 运行

运行需要 Python 3 和 PySide6。建议在 Ubuntu 的 X11 桌面使用。获取源码后，在项目目录执行启动脚本。

```sh
git clone https://github.com/zzjnp112-lgtm/desktop_pet.git
cd desktop_pet
sh start.sh
```

如果使用压缩包，进入解压后的 `desktop-pet` 目录，运行 `sh start.sh` 即可。缺少 PySide6 时，先在项目目录创建并激活虚拟环境，安装依赖后再启动。

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install PySide6
sh start.sh
```

## 操作

| 操作 | 效果 |
|---|---|
| 点击身体 | 挥手、眯眼、冒爱心，睡着时也能唤醒 |
| 拖动和松手 | 拎起、晃腿、落地，记住新位置。跨屏拖动后在新屏活动 |
| 点击透明处 | 操作后面的窗口 |
| 右键 | 走两步、打盹、开关自由散步、调整大小、切换穿透、隐藏、回主屏或退出 |
| 再次启动 | 找回原来那一只，解除穿透并打招呼 |

没有托盘图标时，在项目目录另开一个使用相同 Python 环境的终端，运行 `sh start.sh` 找回小铆，或运行 `sh start.sh --quit` 退出。保留原启动终端，按 Ctrl+C 或发送 SIGTERM 也能保存设置并退出，隐藏时同样有效。

程序只在用户配置目录下的 `xiaomao-pet/desktop.ini` 保存落点、缩放和散步选项。它不设置自启动，不连接模型或互联网。重复启动通过当前用户的本地套接字通知已运行的实例。

## 资源与验证

`assets/robot.png` 是透明精灵图，单帧 64 × 64 像素。`assets/clips.json` 指定各组动作所在行及帧时长。运行时使用这些资源，不依赖绘图工具。

- 重新绘制角色可用 `python3 art/sprites.py`，需要 Pillow。
- 重新生成演示图可用 `python3 art/preview.py`，需要 Pillow 和系统的 Noto Sans CJK 字体。
- 在项目目录执行 `python3 -B -m unittest discover -s tests -v` 运行离线测试。

在隔离的 X11 环境中使用 Python 3.8.10 和 PySide6 6.2.4 验证了手势和窗口行为。真实双屏热插拔、GNOME 托盘菜单与长时间资源占用还需实机验收。Wayland 会话如有 XWayland，启动脚本默认选择 xcb，这一环境尚未实测。

各版本的功能、修复和打包方式见[版本记录](CHANGELOG.md)。
