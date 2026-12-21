/* Experimental ET-8550/L8180 K-only renderer using libgutenprint.
 * Adapted from the workflow in sliedes/gutenprint's printraw.c (msg-20250719).
 * GPL-2.0-or-later; see licenses/GPL-2.0.txt.
 * No transport or printer connection is implemented here.
 */
#include <gutenprint/gutenprint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <getopt.h>
#include <math.h>

static unsigned char *pixels;
static int width, height;
static void noop(stp_image_t *im) { (void)im; }
static int iw(stp_image_t *im) { (void)im; return width; }
static int ih(stp_image_t *im) { (void)im; return height; }
static const char *app(stp_image_t *im) { (void)im; return "L8180 pigment experiment"; }
static stp_image_status_t row(stp_image_t *im, unsigned char *out, size_t limit, int y) {
    (void)im;
    if (y < 0 || y >= height || limit < (size_t)width * 5) return STP_IMAGE_STATUS_ABORT;
    memset(out, 0, (size_t)width * 5);
    for (int x = 0; x < width; x++) out[x * 5] = pixels[(size_t)y * width + x];
    return STP_IMAGE_STATUS_OK;
}
static void writer(void *data, const char *buf, size_t n) {
    if (fwrite(buf, 1, n, (FILE *)data) != n) { perror("write"); exit(1); }
}

int main(int argc, char **argv) {
    char *paper = "A4", *source = "Auto", *direction = "Bidirectional";
    char *resolution = "720sw";
    char *dither = "EvenTone";
    char *media = "Matte";
    double custom_w = 0, custom_h = 0;
    int geometry_only = 0, dpi = 720, borderless = 0, band_enhancement = 1, job_mode = 0;
    const struct option opts[] = {
        {"geometry", no_argument, 0, 'g'}, {"paper", required_argument, 0, 'p'},
        {"source", required_argument, 0, 's'}, {"direction", required_argument, 0, 'd'},
        {"dpi", required_argument, 0, 'r'}, {"width-mm", required_argument, 0, 'w'},
        {"height-mm", required_argument, 0, 'h'},
        {"borderless", no_argument, 0, 'b'},
        {"job-mode", no_argument, 0, 'j'},
        {"pass-multiplier", required_argument, 0, 'm'},
        {"media", required_argument, 0, 'a'},
        {"dither", required_argument, 0, 't'}, {0,0,0,0}
    };
    int option;
    while ((option = getopt_long(argc, argv, "", opts, NULL)) != -1) {
        switch (option) {
        case 'g': geometry_only = 1; break;
        case 'p': paper = optarg; break;
        case 's': source = optarg; break;
        case 'd': direction = optarg; break;
        case 'r':
            if (!strcmp(optarg,"360")) { dpi=360; resolution="360sw"; }
            else if (!strcmp(optarg,"720")) { dpi=720; resolution="720sw"; }
            else { fprintf(stderr,"Supported DPI: 360 or 720\n"); return 2; }
            break;
        case 'w': custom_w = strtod(optarg, NULL); break;
        case 'h': custom_h = strtod(optarg, NULL); break;
        case 'b': borderless = 1; break;
        case 'j': job_mode = 1; break;
        case 'm':
            if (!strcmp(optarg, "1")) band_enhancement = 0;
            else if (!strcmp(optarg, "2")) band_enhancement = 1;
            else if (!strcmp(optarg, "4")) band_enhancement = 2;
            else { fprintf(stderr, "Pass multiplier must be 1, 2 or 4\n"); return 2; }
            break;
        case 't': dither = optarg; break;
        case 'a': media = optarg; break;
        default: return 2;
        }
    }
    if ((!geometry_only && (optind >= argc || (!job_mode && optind != argc-1))) ||
        (geometry_only && optind != argc) ||
        (strcmp(media,"Plain") && strcmp(media,"Matte")) ||
        (strcmp(paper,"A4") && strcmp(paper,"A3") && strcmp(paper,"A3plus") && strcmp(paper,"Letter") && strcmp(paper,"Custom")) ||
        (strcmp(source,"Auto") && strcmp(source,"Rear") && strcmp(source,"Cassette1") &&
         strcmp(source,"Cassette2") && strcmp(source,"RearSlot")) ||
        (strcmp(direction,"Unidirectional") && strcmp(direction,"Bidirectional"))) {
        fprintf(stderr,"Invalid renderer options or input\n"); return 2;
    }
    if (strcmp(dither,"EvenTone") && strcmp(dither,"HybridEvenTone") && strcmp(dither,"Ordered") && strcmp(dither,"Adaptive") && strcmp(dither,"VeryFast")) {
        fprintf(stderr,"Invalid dither algorithm\n"); return 2;
    }
    if (!strcmp(paper,"Custom") && (!isfinite(custom_w) || !isfinite(custom_h) ||
        custom_w < 54 || custom_w > 329 || custom_h < 86 || custom_h > 2000)) {
        fprintf(stderr,"Custom paper must be 54..329 x 86..2000 mm\n"); return 2;
    }
    stp_init();
    const stp_printer_t *printer = stp_get_printer_by_driver("escp2-et8550");
    if (!printer) { fprintf(stderr, "Experimental ET-8550 model unavailable\n"); return 1; }
    stp_vars_t *v = stp_vars_create();
    stp_set_printer_defaults(v, printer);
    stp_set_outfunc(v, writer); stp_set_outdata(v, stdout);
    stp_set_errfunc(v, writer); stp_set_errdata(v, stderr);
    stp_set_string_parameter(v, "Resolution", resolution);
    stp_set_string_parameter(v, "InputImageType", "Raw");
    stp_set_string_parameter(v, "ChannelBitDepth", "8");
    stp_set_string_parameter(v, "RawChannels", "5");
    stp_set_string_parameter(v, "Quality", "None");
    stp_set_string_parameter(v, "ImageType", "None");
    stp_set_string_parameter(v, "PageSize", paper);
    if (!strcmp(paper,"Custom")) {
        stp_set_page_width(v, custom_w*72/25.4);
        stp_set_page_height(v, custom_h*72/25.4);
    }
    stp_set_string_parameter(v, "MediaType", media);
    stp_set_string_parameter(v, "InputSlot", source);
    stp_set_string_parameter(v, "PrintingDirection", direction);
    stp_set_string_parameter(v, "DitherAlgorithm", dither);
    /* Gutenprint's ESC/P2 weave splits the dots over 2^n subpasses. */
    stp_set_int_parameter(v, "BandEnhancement", band_enhancement);
    stp_set_float_parameter(v, "Density", 1.0);
    stp_set_boolean_parameter(v, "FullBleed", borderless);
    stp_dimension_t left, right, bottom, top;
    stp_get_imageable_area(v, &left, &right, &bottom, &top);
    stp_dimension_t pw, ph;
    stp_get_media_size(v, &pw, &ph);
    if (!strcmp(source,"Cassette1") &&
        !((fabs(pw*25.4/72-101.6)<0.2 && fabs(ph*25.4/72-152.4)<0.2) ||
          (fabs(pw*25.4/72-127)<0.2 && fabs(ph*25.4/72-177.8)<0.2))) {
        fprintf(stderr,"Cassette 1 supports 4x6 or 5x7 inch sheets in this utility; use cassette2 or rear for A4.\n"); return 2;
    }
    if (!strcmp(source,"Cassette2") && (pw*25.4/72>216.1 || ph*25.4/72>297.1)) {
        fprintf(stderr,"Cassette 2 is limited to A4/Letter-size sheets; use rear for larger sheets.\n"); return 2;
    }
    if (!strcmp(source,"RearSlot")) {
        if (borderless) { fprintf(stderr,"Rear straight-through slot has a 20 mm bottom margin; borderless is unavailable.\n"); return 2; }
        if (bottom > ph-20*72/25.4) bottom=ph-20*72/25.4;
    }
    stp_set_left(v, left); stp_set_top(v, top);
    stp_set_width(v, right - left); stp_set_height(v, bottom - top);
    if (geometry_only) {
        printf("{\"left\":%.9f,\"top\":%.9f,\"width\":%.9f,\"height\":%.9f,\"dpi\":%d,\"paper_width\":%.9f,\"paper_height\":%.9f}\n",
               (double)left, (double)top, (double)(right-left), (double)(bottom-top), dpi, (double)pw, (double)ph);
        stp_vars_destroy(v); return 0;
    }
    /* Match the Gutenprint CUPS filter. A one-page render still includes
     * both wrappers so it can be audited and previewed independently. */
    if (job_mode) stp_set_string_parameter(v, "JobMode", "Job");
    stp_image_t image = {noop, noop, iw, ih, row, app, noop, NULL};
    for (int page = optind; page < argc; ++page) {
        FILE *in = fopen(argv[page], "rb");
        int maximum; char magic[3];
        if (!in || fscanf(in, "%2s\n%d %d\n%d", magic, &width, &height, &maximum) != 4 ||
            strcmp(magic, "P5") || maximum != 255 || width <= 0 || height <= 0 ||
            width > 10000 || height > 57000 || fgetc(in) != '\n') {
            fprintf(stderr, "Invalid generated PGM input\n"); return 2;
        }
        size_t n = (size_t)width * height;
        if (n > 160000000) { fprintf(stderr,"Raster exceeds 160 megapixel memory limit; use 360 DPI\n"); return 2; }
        pixels = malloc(n);
        if (!pixels || fread(pixels, 1, n, in) != n || fgetc(in) != EOF) {
            fprintf(stderr, "Invalid PGM byte count\n"); return 2;
        }
        fclose(in);
        /* PGM samples are raw K drive (0..255), not grayscale intensities.
         * Python sets the maximum and records it. All four other raw planes
         * remain zero in row(), independently of K density.
         */
        if (job_mode) stp_set_int_parameter(v, "PageNumber", page - optind);
        if (!stp_verify(v)) { fprintf(stderr, "Driver parameter verification failed\n"); return 2; }
        if (job_mode && page == optind && stp_start_job(v, &image) != 1) return 1;
        int status = stp_print(v, &image);
        free(pixels);
        pixels = NULL;
        if (fflush(stdout) || status != 1) { fprintf(stderr, "Render failed: %d\n", status); return 1; }
    }
    if (job_mode && stp_end_job(v, &image) != 1) return 1;
    stp_vars_destroy(v);
    if (fflush(stdout)) return 1;
    return 0;
}
