/* pam-try SERVICE [USER]: run pam_authenticate for SERVICE, print the result
 * and how long it took. Prompts get no answer (as from a PIN-less caller).
 * cc -o pam-try pam-try.c -lpam */
#include <security/pam_appl.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#include <pwd.h>

static int conv(int n, const struct pam_message **m, struct pam_response **r, void *d)
{
	(void)d;
	*r = calloc(n, sizeof(**r));
	for (int i = 0; i < n; i++)
		fprintf(stderr, "  pam msg[%d]: %s\n", m[i]->msg_style, m[i]->msg);
	return PAM_SUCCESS;
}

int main(int argc, char **argv)
{
	struct pam_conv c = { conv, NULL };
	pam_handle_t *h;
	struct timespec a, b;
	const char *user = argc > 2 ? argv[2] : getpwuid(getuid())->pw_name;
	int rc;

	if (argc < 2 || pam_start(argv[1], user, &c, &h) != PAM_SUCCESS)
		return 2;
	clock_gettime(CLOCK_MONOTONIC, &a);
	rc = pam_authenticate(h, 0);
	clock_gettime(CLOCK_MONOTONIC, &b);
	printf("%s: %s after %.2f s\n", argv[1], pam_strerror(h, rc),
	       (b.tv_sec - a.tv_sec) + (b.tv_nsec - a.tv_nsec) / 1e9);
	pam_end(h, rc);
	return rc != PAM_SUCCESS;
}
