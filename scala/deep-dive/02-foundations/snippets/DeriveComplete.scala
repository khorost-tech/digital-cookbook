import shop.foundations.Encoder

// Контроль: у всех полей экземпляры есть.
final case class Coupon(code: String, uses: Int, skus: List[String]) derives Encoder
