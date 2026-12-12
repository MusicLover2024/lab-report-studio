import com.cburch.logisim.file.*;
import java.io.*;

public class Probe {
  public static void main(String[] args) throws Exception {
    System.out.println("headless=" + java.awt.GraphicsEnvironment.isHeadless());
    try {
      Loader loader = new Loader(null);
      LogisimFile f = loader.openLogisimFile(new File(args[0]));
      System.out.println("LOADED circuits=" + f.getCircuits().size());
      for (com.cburch.logisim.circuit.Circuit c : f.getCircuits()) {
        System.out.println("  " + c.getName() + " comps=" + c.getComponents().size());
      }
    } catch (Throwable t) {
      Throwable r = t;
      while (r.getCause() != null) r = r.getCause();
      System.out.println("ROOT CLASS: " + r.getClass().getName());
      System.out.println("ROOT MSG  : " + r.getMessage());
      r.printStackTrace();
    }
  }
}
