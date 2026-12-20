FROM node:24.20.0-slim@sha256:ba849c60be29959425b8734d57b8b4b7d56f98edd9504c9af091d5281095a71e
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY prisma.config.ts tsconfig.json ./
COPY prisma ./prisma
COPY src ./src
RUN npx prisma generate
# сборка вся; ошибки типов записываются, но не останавливают её — их и сравнивает сценарий naive
RUN npx tsc -p . > /app/naive-tsc.txt 2>&1 || true
ENTRYPOINT ["node", "dist/main.js"]
