idf_component_register(SRCS "main.c" "usb_boot.c" "usb_descriptor.c" "media_state.c" "key_engine.c"
                       INCLUDE_DIRS "."
                       PRIV_REQUIRES esp_timer esp_hw_support)
