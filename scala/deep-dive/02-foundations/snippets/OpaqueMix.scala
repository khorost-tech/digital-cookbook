import shop.foundations.Ids.{CustomerId, Sku}

def find(customer: CustomerId, sku: Sku): String = s"$customer/$sku"

// Аргументы перепутаны местами.
def call = find(Sku("sku-1"), CustomerId("alice"))
