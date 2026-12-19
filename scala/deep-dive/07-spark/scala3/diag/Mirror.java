import java.lang.reflect.Method;
public class Mirror { public static void main(String[] a) throws Exception {
  try {
    Class<?> cls = Class.forName("org.apache.spark.sql.classic.SparkSession");
    Object pkg = Class.forName("scala.reflect.runtime.package$").getField("MODULE$").get(null);
    Object universe = pkg.getClass().getMethod("universe").invoke(pkg);
    Method rm = null; for (Method m : universe.getClass().getMethods()) if (m.getName().equals("runtimeMirror")) rm = m;
    Object mirror = rm.invoke(universe, Mirror.class.getClassLoader());
    Method cs = null; for (Method m : mirror.getClass().getMethods()) if (m.getName().equals("classSymbol")) cs = m;
    Object sym = cs.invoke(mirror, cls);
    Object comp = sym.getClass().getMethod("companion").invoke(sym);
    System.out.println("companion " + comp);
  } catch (Throwable t) { Throwable c = t; while (c != null) { System.out.println("CAUSE " + c); c = c.getCause(); } }
}}
