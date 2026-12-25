# Один бинарник, две базы: distroless/static (только бинарник и сертификаты)
# и debian:bookworm-slim (бинарник поверх полноценного дистрибутива).
# Базы — по дайджесту; -mod=readonly: сборка не дописывает go.mod/go.sum сама.
FROM golang:1.27@sha256:e432b43af23a9328d56a7c499be0476810aa344acbcf65fc7c455d4ff5a40602 AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY main.go ./
RUN CGO_ENABLED=0 go build -mod=readonly -trimpath -ldflags "-s -w" -o /out/orders .

FROM gcr.io/distroless/static-debian12:nonroot@sha256:afa5c872c891853ca7fcf1f12c3edb23f7eeef36189728842dd51042ff57f7ab AS distroless
COPY --from=build /out/orders /orders
ENTRYPOINT ["/orders"]

FROM debian:bookworm-slim@sha256:7c7b2c966bc9ee8cedfeef67e0e279108992c77681fa595db4a9d65c06ccc587 AS debian
COPY --from=build /out/orders /usr/local/bin/orders
ENTRYPOINT ["orders"]
