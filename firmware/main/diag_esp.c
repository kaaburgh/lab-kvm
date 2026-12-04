#include "diag.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
static diag_ring ring;
static portMUX_TYPE mux=portMUX_INITIALIZER_UNLOCKED;
uint64_t diag_now_us(void){return (uint64_t)esp_timer_get_time();}
void diag_emit(diag_code code,uint64_t generation,uint32_t value)
{
    portENTER_CRITICAL(&mux);
    diag_ring_add(&ring,diag_now_us(),code,generation,value);
    portEXIT_CRITICAL(&mux);
}
bool diag_read(uint64_t after,diag_page *page)
{
    portENTER_CRITICAL(&mux);
    bool ok=diag_ring_read(&ring,after,page);
    portEXIT_CRITICAL(&mux);
    return ok;
}
