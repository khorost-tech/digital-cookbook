# Сборка клиента в контейнере: Go на хосте читателю не нужен. Образ 1.26.9 — от 10.10.2026.
FROM golang:1.26.9-alpine@sha256:3082400e369fa24d5fc60bca20edab3f6d604e0c5a690ec66b295eff4dd87ade
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY *.go ./
RUN CGO_ENABLED=0 go build -o /usr/local/bin/txclient .
ENTRYPOINT ["txclient"]
