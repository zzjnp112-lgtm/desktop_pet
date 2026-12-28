# 小铆 · 像素机器人桌宠

![小铆挥手、走路与休眠](preview/小铆.gif)

小铆是一只 Linux 像素桌宠。首次启动时，它会在主屏右下角挥手，随后在附近散步。再次启动会回到上次放下的位置。动图和静态预览中的草地是演示背景，运行时小铆周围透明。散步、拖动和抛接可以离线使用，只有发送聊天消息时才请求模型服务。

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
| 双击身体，或右键勾选「显示对话框」 | 打开或收起聊天小框 |
| 按住左键慢拖，或停一下再松手 | 准确放下，记住新位置。跨屏拖动后在新屏活动 |
| 按住左键快速一甩，在移动时松手 | 顺着最后甩动的方向飞出去，落地后轻轻弹一下 |
| 飞行中按住身体 | 接住小铆，可以继续拖动或再甩一次 |
| 点击透明处 | 操作后面的窗口 |
| 右键 | 走两步、打盹、开关自由散步、调整大小、切换穿透、隐藏、回主屏或退出 |
| 再次启动 | 找回原来那一只，解除穿透并打招呼 |

甩动时，小铆根据松手前约 0.1 秒的鼠标速度和移动幅度估算力度。相同方向且前方空间充足时，甩得越快、幅度越大，就飞得越远。按住不动不会蓄力。碰到桌面外沿会减速弹回，两块屏幕的工作区相连且有足够空间时可以直接飞过去。落地后会记住落点。关闭「自由散步」仍然可以抛接。

![向右轻甩两次，再向左用力甩回](preview/抛掷.gif)

没有托盘图标时，在项目目录另开一个使用相同 Python 环境的终端，运行 `sh start.sh` 找回小铆并解除鼠标穿透，或运行 `sh start.sh --quit` 退出。保留原启动终端，按 Ctrl+C 或发送 SIGTERM 也能保存设置并退出，隐藏时同样有效。

程序在用户配置目录下的 `xiaomao-pet/desktop.ini` 保存落点、缩放、自由散步和对话框开关。程序本身不设置自启动。重复启动通过当前用户的本地套接字通知已运行的实例。

## 和小铆聊天

![小铆的聊天小框和示例对话](preview/对话.png)

对话框默认收起。展开后小铆暂停自由散步，拖动和飞行时暂时收起小框，落地后重新显示。按 Enter 或点「发送」提问，Shift+Enter 换行。每条消息最多 2000 字。「停止」会中断接收并把问题放回输入框。按 Esc 或点右上角的 × 收起小框，草稿和正在接收的回复会保留。开启鼠标穿透也会关闭对话框。

小铆只在内存里保留最近六轮完整问答。发送时会附上这几轮文字和角色说明，不额外读取桌面截图、其他会话或项目内容，也不启用工具。「清空」会停止接收并清掉本地对话和草稿。退出后只记住开关。请求使用 `store: false`，服务端的数据保留和计费规则由所选服务决定。

### 对话角色

使用本机 Codex 配置时，可以在下方的 `chat.json` 中加入 `"skill_dir": "/绝对路径/角色目录"`。目录内需要有 `manifest.json`（`entrypoints.default` 指向 `SKILL.md`）、`meta.json`（版本号如 `v1`）及 UTF-8 编码的 `SKILL.md`。小铆按该角色聊天，默认口吻和下方的简短风格文件会暂停使用。移除 `skill_dir` 可恢复原设置。

聊天框顶部显示 Skill 版本。悬停可查看原文字节数和请求状态。每次发送时，小铆重新读取 `SKILL.md`，将完整原文作为角色指令交给所选模型。请先确认文件内容和传输方式。无法读取或超过 256 KiB 时会停止发送并保留草稿。小铆不会附加原始语料、历史版本或运行包内脚本。

想调整小铆的说话方式，可以在用户配置目录下的 `xiaomao-pet/skill.md` 写入语气和措辞偏好（UTF-8，最多 4096 字）。每次发送消息时，文件全文会随角色说明发给当前模型。请勿放入聊天记录、身份资料或密钥。编辑后下一条消息生效，移除或清空文件即可恢复默认口吻。

### 连接模型

可选择以下一种方式使用兼容 [OpenAI Responses API](https://developers.openai.com/api/docs/guides/streaming-responses/) 的服务。未配置时，其他桌宠功能仍可正常使用。

- **独立 API 密钥**　给启动小铆的进程设置 `OPENAI_API_KEY`。可选 `OPENAI_MODEL` 和 `OPENAI_BASE_URL`，默认模型为 `gpt-6.3-astra`，默认服务为 `https://api.openai.com/v1`。修改环境变量后需退出再启动。
- **复用本机 Codex 的 API 密钥**　在 `~/.config/xiaomao-pet/chat.json` 中保存 `{"codex_base_url":"https://api.openai.com/v1"}`，自定义网关需填入自己的完整基础地址，末尾不加 `/responses`。若设置了 `XDG_CONFIG_HOME`，则使用该目录下的 `xiaomao-pet/chat.json`。Python 3.11 以下先执行 `python3 -m pip install tomli`。此文件优先于环境变量，删除后恢复独立模式。

复用模式在发送时核对 `~/.codex/config.toml` 当前模型服务的地址，匹配后才从 `~/.codex/auth.json` 读取 API 密钥。仅支持基于 API 密钥的登录和 Responses 接口，不使用 ChatGPT 登录令牌。更换服务后请先清空旧对话。

优先使用 HTTPS。回环地址和复用模式下明确指定的内网 IP 可以使用 HTTP，此时密钥、角色原文和对话在传输途中没有 TLS 加密。请勿把密钥写入聊天消息、角色文件、项目文件或版本库。

## 资源与验证

`assets/robot.png` 是透明精灵图，单帧 64 × 64 像素。`assets/clips.json` 指定各组动作所在行及帧时长。运行时使用这些资源，不依赖绘图工具。

- 重新绘制角色可用 `python3 art/sprites.py`，需要 Pillow。
- 重新生成演示图可用 `python3 art/preview.py`，需要 Pillow 和系统的 Noto Sans CJK 字体。
- 在项目目录执行 `python3 -m art.throw_preview`，使用实际抛掷算法和精灵图生成抛接演示，需要 Pillow 和 PySide6。
- 在项目目录执行 `python3 -B -m unittest discover -s tests -v` 运行测试。聊天网络测试使用临时的本机回环服务和虚拟密钥。

在隔离的 X11 环境中使用 Python 3.8.10 和 PySide6 6.2.4 验证了手势和窗口行为。真实双屏热插拔、GNOME 托盘菜单与长时间资源占用还需实机验收。Wayland 会话如有 XWayland，启动脚本默认选择 xcb，这一环境尚未实测。

各版本的功能、修复和打包方式见[版本记录](CHANGELOG.md)。
