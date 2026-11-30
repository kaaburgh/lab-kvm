#pragma once
#include "esp_err.h"

/* Opt-in board-specific adapter for a verified T-Embed Plus with no
 * external nRF24 module. Called once by the USB owner before USB starts.
 * No format, no raw-sector export, no card power GPIO changes. */
esp_err_t board_sd_attach_boot_image(void);

#define LABKVM_SD_DIRECTORY "/labkvm_sd/LABKVM"
esp_err_t board_sd_mount_managed(void);
