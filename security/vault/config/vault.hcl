# Vault стенда: режим server с файловым хранилищем — init и unseal делает
# скрипт стенда. TLS выключен только потому, что Vault доступен лишь внутри
# сети compose; в проде листенер — с TLS.
storage "file" {
  path = "/vault/file"
}
listener "tcp" {
  address     = "0.0.0.0:8200"
  tls_disable = true
}
disable_mlock = true
ui            = false
