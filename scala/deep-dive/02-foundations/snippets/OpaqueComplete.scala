import shop.foundations.Ids.{Cents, CustomerId, Sku, value}

def find(customer: CustomerId, sku: Sku): String = s"$customer/$sku"

// Контроль: аргументы на своих местах, деньги складываются через расширение.
def call = find(CustomerId("alice"), Sku("sku-1"))
def total = (Cents(1500) + Cents(4200)).value
