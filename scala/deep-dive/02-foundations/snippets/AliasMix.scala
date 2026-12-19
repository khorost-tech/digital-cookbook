import shop.foundations.Ids.{CustomerAlias, SkuAlias}

def find(customer: CustomerAlias, sku: SkuAlias): String = s"$customer/$sku"

// Аргументы перепутаны местами.
def call = find("sku-1": SkuAlias, "alice": CustomerAlias)
