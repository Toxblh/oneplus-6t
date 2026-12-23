/* LD_PRELOAD for gsd-color (gnome-settings-daemon 51). Its D-Bus property Temperature is writable, but the
 * setter does not emit PropertiesChanged, so phosh, which draws the colour temperature, never hears of it.
 * Wraps the setter and sends the signal. Not needed once gsd-color-manager.c does it itself.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <gio/gio.h>

#define COLOR "org.gnome.SettingsDaemon.Color"

static GDBusInterfaceSetPropertyFunc real_set;

static gboolean
set_property (GDBusConnection *bus, const char *sender, const char *path, const char *iface,
              const char *name, GVariant *value, GError **error, gpointer data)
{
  if (!real_set (bus, sender, path, iface, name, value, error, data))
    return FALSE;
  if (g_str_equal (name, "Temperature")) {
    GVariantDict changed;

    g_variant_dict_init (&changed, NULL);
    g_variant_dict_insert_value (&changed, name, value);
    g_dbus_connection_emit_signal (bus, NULL, path, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                   g_variant_new ("(s@a{sv}as)", iface, g_variant_dict_end (&changed), NULL), NULL);
  }
  return TRUE;
}

guint
g_dbus_connection_register_object (GDBusConnection *bus, const char *path, GDBusInterfaceInfo *info,
                                   const GDBusInterfaceVTable *vtable, gpointer data, GDestroyNotify destroy,
                                   GError **error)
{
  static GDBusInterfaceVTable ours;   /* GDBus copies the table */
  typeof (g_dbus_connection_register_object) *next = dlsym (RTLD_NEXT, "g_dbus_connection_register_object");

  if (g_str_equal (info->name, COLOR) && vtable && vtable->set_property) {
    ours = *vtable;
    real_set = vtable->set_property;
    ours.set_property = set_property;
    vtable = &ours;
  }
  return next (bus, path, info, vtable, data, destroy, error);
}
