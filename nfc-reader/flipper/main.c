// SPDX-License-Identifier: GPL-3.0-or-later
#include "mosgortrans_util.h"

int main(void) {
    MfClassicBlock block;
    FuriString output = {0};
    if(fread(&block, 1, sizeof(block), stdin) != sizeof(block) || getchar() != EOF)
        return 2;
    if(!mosgortrans_parse_transport_block(&block, &output)) return 1;
    puts(output.text);
    return 0;
}
