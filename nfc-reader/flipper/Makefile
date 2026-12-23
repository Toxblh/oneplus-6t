CFLAGS ?= -O2 -Wall -Wformat -Werror=format
mosgortrans: main.c mosgortrans_util.c mosgortrans_util.h
	$(CC) $(CPPFLAGS) $(CFLAGS) main.c mosgortrans_util.c $(LDFLAGS) -o $@
