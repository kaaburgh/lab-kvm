idf_component_register(SRCS "main.c" "diag_ring.c" "diag_esp.c" "usb_boot.c" "usb_descriptor.c" "media_state.c" "media_file.c" "media_journal.c" "media_stage.c" "storage_service.c" "key_engine.c" "msc_empty.c" "board_sd.c" "net_control.c"
                       INCLUDE_DIRS "."
                       PRIV_REQUIRES esp_timer esp_hw_support usb esp_wifi esp_event esp_netif nvs_flash esp_https_server json fatfs sdmmc esp_driver_gpio esp_driver_spi esp_driver_sdspi mbedtls
                       WHOLE_ARCHIVE)

idf_component_get_property(tusb_lib espressif__tinyusb COMPONENT_LIB)
target_include_directories(${tusb_lib} PRIVATE "${CMAKE_CURRENT_LIST_DIR}")
