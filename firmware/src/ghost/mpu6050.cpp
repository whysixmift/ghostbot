#include "ghost/mpu6050.hpp"

namespace ghost {
namespace {

constexpr uint8_t kWhoAmI = 0x75;
constexpr uint8_t kPowerManagement1 = 0x6B;
constexpr uint8_t kSampleRateDivider = 0x19;
constexpr uint8_t kConfiguration = 0x1A;
constexpr uint8_t kGyroConfiguration = 0x1B;
constexpr uint8_t kAccelConfiguration = 0x1C;
constexpr uint8_t kAccelOutput = 0x3B;

int16_t toInt16(uint8_t high, uint8_t low) {
  return static_cast<int16_t>((static_cast<uint16_t>(high) << 8) | low);
}

}  // namespace

bool Mpu6050::begin(TwoWire& wire, uint8_t address, uint8_t* identity) {
  wire_ = &wire;
  address_ = address;

  uint8_t whoAmI = 0;
  if (!readRegisters(kWhoAmI, &whoAmI, 1)) return false;
  if (identity != nullptr) *identity = whoAmI;
  if (whoAmI != 0x68 && whoAmI != 0x74) return false;

  return writeRegister(kPowerManagement1, 0x00) &&
         writeRegister(kConfiguration, 0x03) &&
         writeRegister(kSampleRateDivider, 0x13) &&
         writeRegister(kGyroConfiguration, 0x08) &&
         writeRegister(kAccelConfiguration, 0x08);
}

bool Mpu6050::read(ImuSample& sample) {
  uint8_t data[14];
  if (!readRegisters(kAccelOutput, data, sizeof(data))) return false;

  constexpr float kAccelLsbPerG = 8192.0f;
  constexpr float kGyroLsbPerDps = 65.5f;
  sample.ax = toInt16(data[0], data[1]) / kAccelLsbPerG;
  sample.ay = toInt16(data[2], data[3]) / kAccelLsbPerG;
  sample.az = toInt16(data[4], data[5]) / kAccelLsbPerG;
  sample.gx = toInt16(data[8], data[9]) / kGyroLsbPerDps;
  sample.gy = toInt16(data[10], data[11]) / kGyroLsbPerDps;
  sample.gz = toInt16(data[12], data[13]) / kGyroLsbPerDps;
  return true;
}

bool Mpu6050::writeRegister(uint8_t reg, uint8_t value) {
  if (wire_ == nullptr) return false;
  wire_->beginTransmission(address_);
  wire_->write(reg);
  wire_->write(value);
  return wire_->endTransmission() == 0;
}

bool Mpu6050::readRegisters(uint8_t reg, uint8_t* buffer, uint8_t count) {
  if (wire_ == nullptr) return false;
  wire_->beginTransmission(address_);
  wire_->write(reg);
  if (wire_->endTransmission(false) != 0) return false;
  if (wire_->requestFrom(address_, count, static_cast<uint8_t>(true)) != count) {
    return false;
  }
  for (uint8_t index = 0; index < count; ++index) {
    buffer[index] = static_cast<uint8_t>(wire_->read());
  }
  return true;
}

}  // namespace ghost
