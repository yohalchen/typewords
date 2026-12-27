# TypeWords · Yohal 定制版

基于 [zyronon/TypeWords](https://github.com/zyronon/TypeWords) 的开源衍生版本，由 Yohal Chen 维护。线上体验：[e.yohal.cn](https://e.yohal.cn/)。保留原作者及贡献者版权声明，遵循 **GNU GPL v3.0**（见 LICENSE）。

## 在原版基础上的功能

- 待背单词、复习计划、记忆卡片和学习进度。
- 英汉词典搜索、词义、发音、查词历史与生词收藏。
- 文章阅读、双语阅读、章节导航、私人书籍导入、翻译任务、句子朗读。
- 账户登录、书架与学习数据同步、默认页面设置。

## 本地运行

需要 Node.js 与 pnpm：

```sh
pnpm install --frozen-lockfile
pnpm dev
```

静态发布：`ORIGIN=https://your-domain.example HOST=your-domain.example pnpm generate`，输出 `.output/public`。账户、词典、翻译与云语音服务需自建 `services/account_server.py`，配置独立环境变量，详见 `services/README.md`。

本仓库包含前后端源代码及可公开授权的数据，不包含生产账号数据库、环境密钥、私人书籍、部署主机专用脚本、个人二维码或未确认再分发授权的《新概念英语》教材正文。可通过界面导入自己有权使用的学习资料。ECDICT 数据按其 MIT 许可，补充词典数据遵循 CC BY-SA 4.0，参见 `public/licenses/`。

原项目、作者与贡献者：[zyronon/TypeWords](https://github.com/zyronon/TypeWords)。基于上游提交 `1bcc2a2`，本定制版与上游独立维护。
