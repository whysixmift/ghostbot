#pragma once

#ifndef GHOST_I2C_SDA_PIN
#define GHOST_I2C_SDA_PIN 4
#endif

#ifndef GHOST_I2C_SCL_PIN
#define GHOST_I2C_SCL_PIN 5
#endif

#ifndef GHOST_OLED_ADDRESS
#define GHOST_OLED_ADDRESS 0x3C
#endif

namespace ghost {

constexpr int kI2cSdaPin = GHOST_I2C_SDA_PIN;
constexpr int kI2cSclPin = GHOST_I2C_SCL_PIN;
constexpr unsigned char kOledAddress = GHOST_OLED_ADDRESS;

}  // namespace ghost
