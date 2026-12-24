#ifndef RECORDER_TRACE_H
#define RECORDER_TRACE_H
#include <stdint.h>

#ifdef RECORDER_USB_TRACE
void recorder_usb_trace(const char *stage,uint32_t value);
#else
#define recorder_usb_trace(stage, value) ((void)0)
#endif

#endif
