/* A phoc with a touch screen that's driven from a fifo, for testing without hardware:
 *   touch-phoc phoc.ini socket fifo 'command'
 * fifo lines: swipe X1 Y1 X2 Y2 MSEC | tap X Y  (logical pixels) */
#include "phoc-config.h"
#include "input.h"
#include "seat.h"
#include "server.h"
#include "settings.h"
#include <stdio.h>
#include <glib-unix.h>
#include <fcntl.h>
#include <unistd.h>
#include <wlr/interfaces/wlr_keyboard.h>
#include <wlr/interfaces/wlr_touch.h>
#include <wlr/util/log.h>
#include <wlr/types/wlr_output_layout.h>
#include "desktop.h"

static struct wlr_touch touch;
static struct wlr_keyboard keyboard;
static const struct wlr_touch_impl touch_impl = { .name = "t" };
static const struct wlr_keyboard_impl keyboard_impl = { .name = "k" };
static double x1, y1_, x2, y2;
static int step, steps;

static gboolean tick (gpointer unused)
{
  struct wlr_box box;
  uint32_t now = g_get_monotonic_time () / 1000;
  wlr_output_layout_get_box (phoc_server_get_desktop (phoc_server_get_default ())->layout, NULL, &box);
  double x = (x1 + (x2 - x1) * MIN (step, steps) / steps) / box.width;
  double y = (y1_ + (y2 - y1_) * MIN (step, steps) / steps) / box.height;
  gboolean more = TRUE;
  if (step == 0) {
    wl_signal_emit_mutable (&touch.events.down, (&(struct wlr_touch_down_event) { &touch, now, 0, x, y }));
  } else if (step <= steps) {
    wl_signal_emit_mutable (&touch.events.motion, (&(struct wlr_touch_motion_event) { &touch, now, 0, x, y }));
  } else {
    wl_signal_emit_mutable (&touch.events.up, (&(struct wlr_touch_up_event) { &touch, now, 0 }));
    more = FALSE;
  }
  wl_signal_emit_mutable (&touch.events.frame, NULL);
  step++;
  return more;
}

static gboolean on_line (GIOChannel *ch, GIOCondition cond, gpointer unused)
{
  g_autofree char *line = NULL;
  int ms = 60;
  if (g_io_channel_read_line (ch, &line, NULL, NULL, NULL) != G_IO_STATUS_NORMAL || !line)
    return TRUE;
  if (sscanf (line, "swipe %lf %lf %lf %lf %d", &x1, &y1_, &x2, &y2, &ms) != 5) {
    if (sscanf (line, "tap %lf %lf", &x1, &y1_) != 2)
      return TRUE;
    x2 = x1; y2 = y1_;
  }
  step = 0; steps = MAX (1, ms / 10);
  g_timeout_add (10, tick, NULL);
  return TRUE;
}

int main (int argc, char **argv)
{
  g_assert (argc == 5);
  wlr_log_init (WLR_ERROR, NULL);
  PhocServer *server = phoc_server_get_default ();
  GMainLoop *loop = g_main_loop_new (NULL, FALSE);
  PhocConfig *config = phoc_config_new_from_file (argv[1]);
  config->socket = g_strdup (argv[2]);
  config->xwayland = FALSE;
  g_assert (phoc_server_setup (server, config, argv[4], loop, PHOC_SERVER_FLAG_NONE));
  PhocSeat *seat = phoc_server_get_last_active_seat (server);
  wlr_touch_init (&touch, &touch_impl, "t");
  phoc_seat_add_device (seat, &touch.base);
  wlr_keyboard_init (&keyboard, &keyboard_impl, "k");
  phoc_seat_add_device (seat, &keyboard.base);
  GIOChannel *ch = g_io_channel_unix_new (open (argv[3], O_RDWR | O_NONBLOCK));
  g_io_add_watch (ch, G_IO_IN, on_line, NULL);
  g_main_loop_run (loop);
  return 0;
}
