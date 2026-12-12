import java.util.prefs.*;
import java.util.*;

public class MemPrefsFactory implements PreferencesFactory {
  public static final MemPrefs ROOT = new MemPrefs(null, "");
  public Preferences userRoot() { return ROOT; }
  public Preferences systemRoot() { return ROOT; }
  public static class MemPrefs extends AbstractPreferences {
    private final Map<String,String> vals = new HashMap<String,String>();
    private final Map<String,MemPrefs> kids = new HashMap<String,MemPrefs>();
    MemPrefs(AbstractPreferences parent, String name) { super(parent, name); }
    protected void putSpi(String key, String value) { vals.put(key, value); }
    protected String getSpi(String key) { return vals.get(key); }
    protected void removeSpi(String key) { vals.remove(key); }
    protected void removeNodeSpi() {}
    protected String[] keysSpi() { return vals.keySet().toArray(new String[0]); }
    protected String[] childrenNamesSpi() { return kids.keySet().toArray(new String[0]); }
    protected AbstractPreferences childSpi(String name) {
      MemPrefs p = kids.get(name);
      if (p == null) { p = new MemPrefs(this, name); kids.put(name, p); }
      return p;
    }
    protected void syncSpi() {}
    protected void flushSpi() {}
    public boolean isUserNode() { return true; }
  }
}
