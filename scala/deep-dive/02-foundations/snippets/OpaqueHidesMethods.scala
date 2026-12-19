import shop.foundations.Ids.Sku

// Снаружи Sku — не String: методов строки у него нет.
def length(sku: Sku): Int = sku.length
