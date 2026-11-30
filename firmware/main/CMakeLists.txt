idf_component_register(SRCS "main.c" "usb_boot.c" "usb_descriptor.c" "media_state.c" "key_engine.c" "msc_empty.c"
                       INCLUDE_DIRS "."
                       PRIV_REQUIRES esp_timer esp_hw_support usb
                       WHOLE_ARCHIVE)

idf_component_get_property(tusb_lib espressif__tinyusb COMPONENT_LIB)
target_include_directories(${tusb_lib} PRIVATE "${CMAKE_CURRENT_LIST_DIR}")
