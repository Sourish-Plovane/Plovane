#include <stdio.h>

/* Count lines. */
static int count_lines(const char *s) {
    int n = 0;
    while (*s) { if (*s++ == '\n') n++; }
    return n;
}

int main(int argc, char **argv) {
    return count_lines(argv[0]);
}
