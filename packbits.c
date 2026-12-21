/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Accelerate only the PackBits accounting loop. No writes, allocations or
 * printer commands. Return consumed bytes, or -1 (truncated) / -2 (overflow).
 * The Python parser remains the reference and handles decoded observers. */
#include <stddef.h>
#include <stdint.h>

ptrdiff_t count_packbits(const uint8_t *data, size_t length, size_t offset,
                         size_t expected, size_t *nonzero) {
    if (offset > length) return -1;
    size_t i = offset, count = 0;
    while (expected) {
        if (i == length) return -1;
        unsigned code = data[i++];
        if (code == 128) continue;
        size_t amount = code < 128 ? code + 1 : 257 - code;
        if (amount > expected) return -2;
        if (code < 128) {
            if (amount > length - i) return -1;
            for (size_t j = 0; j < amount; j++) count += data[i+j] != 0;
            i += amount;
        } else {
            if (i == length) return -1;
            if (data[i++]) count += amount;
        }
        expected -= amount;
    }
    *nonzero = count;
    return (ptrdiff_t)(i - offset);
}
