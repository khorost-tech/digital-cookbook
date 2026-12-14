# Vault Agent: входит по AppRole, держит токен и рисует креды PostgreSQL в
# файл. Lease кредов продлевает сам, у max_ttl — берёт новые и перерисовывает.
vault {
  address = "http://vault:8200"
}
auto_auth {
  method "approle" {
    config = {
      role_id_file_path                   = "/out/agent/role_id"
      secret_id_file_path                 = "/out/agent/secret_id"
      remove_secret_id_file_after_reading = false
    }
  }
}
template {
  contents    = "{{ with secret \"db/creds/agent\" }}PGUSER={{ .Data.username }}\nPGPASSWORD={{ .Data.password }}\n{{ end }}"
  destination = "/secrets/db.env"
}
