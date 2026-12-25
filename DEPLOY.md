# 最快上线

这个项目可以直接作为一个 Docker Web 服务运行。生产环境至少要配置 `BACKUP_API_KEY`，并给 `/app/data` 挂载持久化磁盘。数据库和上传的简历都保存在这个目录。

```bash
cp .env.example .env
# 编辑 .env 填入 API Key
docker build -t jianpin .
docker run -d --name jianpin --restart unless-stopped \
  --env-file .env -p 8000:8000 \
  -v "$(pwd)/data:/app/data" jianpin
```

访问 `http://服务器地址:8000`。云平台若提供 `PORT` 环境变量，镜像会自动使用它。

本机临时公网试用仍可运行 `./start_public.sh`。脚本每次生成独立的试用数据库，不会复用仓库里的演示数据，也不会改正式库。

## Render 免费版

仓库根目录已经放好 `render.yaml`。把 `jianpin` 目录推到 GitHub 后，在 Render 选择 **New → Blueprint**，连接这个仓库即可。创建时填入 `BACKUP_API_KEY`，建议同时设置 `JIANPIN_DEMO_USER` 和 `JIANPIN_DEMO_PASSWORD`。

免费服务在无访问时会休眠，首次访问需要等待唤醒。免费实例没有持久化磁盘，数据库和上传的简历只适合演示，重启或重新部署后可能丢失。
