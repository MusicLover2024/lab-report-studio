import com.cburch.logisim.file.*;
import com.cburch.logisim.circuit.*;
import com.cburch.logisim.proj.*;
import com.cburch.logisim.comp.*;
import com.cburch.logisim.data.*;
import java.awt.*;
import java.awt.image.*;
import java.io.*;
import java.util.*;
import javax.swing.JPanel;
import javax.imageio.ImageIO;

/**
 * Logisim .circ -> PNG 渲染器（命令行版）
 *
 * 用法:
 *   java -cp "classes;logisim_classes" RenderCircuit <file.circ> <outdir> <scale> [名字1,名字2,...]
 *
 * 不给名字时渲染文件中全部「主电路」（main 优先），
 * 子电路（被当作库元件用的）跳过。
 */
public class RenderCircuit {

  /**
   * 静默 Loader：Logisim 遇到缺失的库文件时会弹 JOptionPane，
   * 命令行下没人点按钮就永久卡住。这里把错误直接变成异常。
   */
  static class QuietLoader extends Loader {
    QuietLoader() { super(null); }
    @Override public void showError(String message) {
      throw new RuntimeException("LOAD_ERROR " + message);
    }
  }

  public static void main(String[] args) throws Exception {
    if (args.length < 3) {
      System.out.println("usage: RenderCircuit <file.circ> <outdir> <scale> [names]");
      System.exit(2);
    }
    String circPath = args[0];
    File outDir = new File(args[1]);
    if (!outDir.exists()) outDir.mkdirs();
    int scale = Integer.parseInt(args[2]);
    String nameFilter = args.length > 3 ? args[3] : null;

    Loader loader = new QuietLoader();
    LogisimFile file;
    try {
      file = loader.openLogisimFile(new File(circPath));
    } catch (RuntimeException e) {
      System.out.println("ERROR\t" + e.getMessage());
      System.exit(3);
      return;
    }
    if (file == null) {
      System.out.println("ERROR\t文件无法打开: " + circPath);
      System.exit(1);
    }

    // 找出被主电路引用的子电路（这些不单独出图，除非用户点名）
    Set<String> usedAsSub = new HashSet<String>();
    for (Circuit c : file.getCircuits()) {
      collectSubcircuits(c, usedAsSub);
    }

    java.util.List<String> targets = new java.util.ArrayList<String>();
    if (nameFilter != null && nameFilter.trim().length() > 0) {
      for (String s : nameFilter.split(",")) {
        String n = s.trim();
        if (n.length() > 0) targets.add(n);
      }
    } else {
      for (Circuit c : file.getCircuits()) {
        String n = c.getName();
        boolean isMain = (c == file.getMainCircuit());
        boolean isSub = usedAsSub.contains(n);
        boolean empty = c.getNonWires().isEmpty();
        if (empty) continue;
        if (isMain || !isSub) targets.add(n);
      }
      if (targets.isEmpty()) {
        for (Circuit c : file.getCircuits()) {
          if (!c.getNonWires().isEmpty()) targets.add(c.getName());
        }
      }
    }

    if (targets.isEmpty()) {
      System.out.println("ERROR\t没有可渲染的电路");
      System.exit(1);
    }

    Project proj = new Project(file);
    for (String name : targets) {
      Circuit c = file.getCircuit(name);
      if (c == null) {
        System.out.println("MISS\t" + name);
        continue;
      }
      try {
        File png = render(proj, file, c, outDir, scale, name);
        System.out.println("OK\t" + name + "\t" + png.getAbsolutePath()
            + "\t" + (int) png.length());
      } catch (Throwable t) {
        System.out.println("FAIL\t" + name + "\t" + t);
      }
    }
    System.out.flush();
    System.exit(0);
  }

  private static void collectSubcircuits(Circuit c, Set<String> acc) {
    for (com.cburch.logisim.comp.Component comp : c.getNonWires()) {
      if (comp instanceof com.cburch.logisim.instance.Instance) {
        Object o = ((com.cburch.logisim.instance.Instance) comp).getFactory();
        if (o instanceof com.cburch.logisim.circuit.SubcircuitFactory) {
          acc.add(((com.cburch.logisim.circuit.SubcircuitFactory) o)
              .getSubcircuit().getName());
        }
      }
    }
  }

  private static File render(Project proj, LogisimFile file, Circuit c,
                            File outDir, int scale, String name) throws Exception {
    CircuitState state = new CircuitState(proj, c);
    try {
      state.getPropagator().propagate();
    } catch (Throwable t) {
      // 有些电路（含未接时钟的时序电路）传播会报错，继续出图
    }

    Bounds b = tightBounds(c, 16);
    int margin = 16;
    int w = (b.getWidth() + 2 * margin) * scale;
    int h = (b.getHeight() + 2 * margin) * scale;
    if (w < 40) w = 40;
    if (h < 40) h = 40;
    // 超大电路降采样，避免图片爆掉
    while (w > 8000 || h > 8000) {
      scale = scale - 1;
      if (scale < 1) { scale = 1; break; }
      w = (b.getWidth() + 2 * margin) * scale;
      h = (b.getHeight() + 2 * margin) * scale;
    }

    BufferedImage img = new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB);
    Graphics2D g = img.createGraphics();
    g.setRenderingHint(RenderingHints.KEY_ANTIALIASING,
        RenderingHints.VALUE_ANTIALIAS_ON);
    g.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING,
        RenderingHints.VALUE_TEXT_ANTIALIAS_ON);
    g.setColor(Color.WHITE);
    g.fillRect(0, 0, w, h);
    g.scale(scale, scale);
    g.translate(-b.getX() + margin, -b.getY() + margin);

    JPanel dest = new JPanel();
    dest.setSize(w, h);
    ComponentDrawContext ctx = new ComponentDrawContext(dest, c, state, g, g);
    ctx.setShowColor(true);
    ctx.setShowState(false);

    // 先画元件，再画导线，避免导线压在元件标签上
    for (com.cburch.logisim.comp.Component comp : c.getComponents()) {
      if (!(comp instanceof Wire)) {
        try { comp.draw(ctx); } catch (Throwable t) { }
      }
    }
    for (com.cburch.logisim.comp.Component comp : c.getComponents()) {
      if (comp instanceof Wire) {
        try { comp.draw(ctx); } catch (Throwable t) { }
      }
    }
    g.dispose();

    File out = new File(outDir, safeName(name) + ".png");
    ImageIO.write(img, "png", out);
    return out;
  }

  /** 按实际元件的位置算紧凑包围盒，去掉 Logisim 画布自带的大片空白。 */
  private static Bounds tightBounds(Circuit c, int pad) {
    int x0 = Integer.MAX_VALUE, y0 = Integer.MAX_VALUE;
    int x1 = Integer.MIN_VALUE, y1 = Integer.MIN_VALUE;
    boolean any = false;
    for (com.cburch.logisim.comp.Component comp : c.getComponents()) {
      Bounds cb = comp.getBounds();
      if (cb == null || cb.getWidth() <= 0) continue;
      any = true;
      x0 = Math.min(x0, cb.getX());
      y0 = Math.min(y0, cb.getY());
      x1 = Math.max(x1, cb.getX() + cb.getWidth());
      y1 = Math.max(y1, cb.getY() + cb.getHeight());
    }
    if (!any) return c.getBounds();
    x0 -= pad; y0 -= pad; x1 += pad; y1 += pad;
    return Bounds.create(x0, y0, x1 - x0, y1 - y0);
  }

  private static String safeName(String s) {
    StringBuilder sb = new StringBuilder();
    for (char ch : s.toCharArray()) {
      if ("\\/:*?\"<>|".indexOf(ch) >= 0) sb.append('_');
      else sb.append(ch);
    }
    String r = sb.toString().trim();
    return r.length() == 0 ? "circuit" : r;
  }
}
