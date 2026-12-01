#include "wifi_retry.h"
#include <assert.h>
#include <stdio.h>
int main(void)
{
    wifi_retry r={0};
    assert(!wifi_retry_take(&r,0));
    wifi_retry_start(&r);
    assert(wifi_retry_take(&r,0));
    assert(!wifi_retry_take(&r,1));
    /* AP missing for many attempts, including immediate API errors. */
    for(uint64_t i=1;i<=12;i++){
        wifi_retry_disconnected(&r);
        assert(!wifi_retry_take(&r,i*LABKVM_WIFI_RETRY_US-1));
        assert(wifi_retry_take(&r,i*LABKVM_WIFI_RETRY_US));
        assert(!wifi_retry_take(&r,i*LABKVM_WIFI_RETRY_US));
    }
    wifi_retry_connected(&r);
    assert(!wifi_retry_take(&r,20*LABKVM_WIFI_RETRY_US));
    wifi_retry_disconnected(&r);
    assert(wifi_retry_take(&r,21*LABKVM_WIFI_RETRY_US));
    wifi_retry_stop(&r);
    wifi_retry_disconnected(&r);
    assert(!wifi_retry_take(&r,100*LABKVM_WIFI_RETRY_US));
    puts("Wi-Fi retry policy: PASS (12 attempts, recovery, rate limit, stop)");
}
