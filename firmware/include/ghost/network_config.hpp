#pragma once

#include <stddef.h>
#include <stdint.h>

#if __has_include("ghost/private_config.hpp")
#include "ghost/private_config.hpp"
#else
#define GHOST_WIFI_SSID ""
#define GHOST_WIFI_PASSWORD ""
#define GHOST_BACKEND_HOST ""
#define GHOST_BACKEND_PORT 8765
#define GHOST_BACKEND_PATH "/ghost/ws"
#endif

namespace ghost {

constexpr const char* kWifiSsid = GHOST_WIFI_SSID;
constexpr const char* kWifiPassword = GHOST_WIFI_PASSWORD;
constexpr const char* kBackendHost = GHOST_BACKEND_HOST;
constexpr uint16_t kBackendPort = GHOST_BACKEND_PORT;
constexpr const char* kBackendPath = GHOST_BACKEND_PATH;
constexpr uint8_t kProtocolVersion = 1;
constexpr size_t kMaxProtocolMessageBytes = 256;

}  // namespace ghost
