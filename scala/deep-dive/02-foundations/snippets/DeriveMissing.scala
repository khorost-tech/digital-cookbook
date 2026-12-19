import shop.foundations.Encoder

// У поля expires нет экземпляра Encoder.
final case class Coupon(code: String, expires: java.time.LocalDate) derives Encoder
