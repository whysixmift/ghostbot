#include <Arduino.h>
#include <U8g2lib.h>
#include <Wire.h>

#include "ghost/animation.hpp"
#include "ghost/board_config.hpp"
#include "ghost/device_link.hpp"
#include "ghost/motion.hpp"
#include "ghost/mpu6050.hpp"
#include "ghost/network_config.hpp"
#include "ghost/renderer.hpp"
#include "ghost/serial_link.hpp"
#include "ghost/state_machine.hpp"

namespace {

U8G2_SSD1306_128X64_NONAME_F_HW_I2C display(U8G2_R0, U8X8_PIN_NONE);
ghost::AnimationEngine animation;
ghost::StateMachine stateMachine(animation);
ghost::Renderer renderer;
ghost::Mpu6050 imu;
ghost::MotionDetector motionDetector;
ghost::DeviceLink deviceLink(stateMachine);
ghost::SerialLink serialLink(stateMachine);
ghost::Framebuffer currentFrame;
ghost::Framebuffer previousFrame;
bool displayReady = false;
bool imuReady = false;
bool hasPreviousFrame = false;
uint32_t lastFrameAt = 0;
uint32_t lastImuReadAt = 0;
constexpr uint32_t kFrameIntervalMs = 33;
constexpr uint32_t kImuIntervalMs = 20;

void logI2cDevices() {
  Serial.print("I2C devices:");
  bool found = false;
  for (uint8_t address = 0x08; address <= 0x77; ++address) {
    Wire.beginTransmission(address);
    if (Wire.endTransmission() == 0) {
      Serial.print(" 0x");
      if (address < 0x10) Serial.print('0');
      Serial.print(address, HEX);
      found = true;
    }
  }
  if (!found) Serial.print(" none");
  Serial.println();
}

void updateDisplay(uint32_t nowMs) {
  if (!displayReady || nowMs - lastFrameAt < kFrameIntervalMs) return;
  lastFrameAt = nowMs;

  renderer.render(animation.pose(), currentFrame);
  ghost::DirtyTiles dirty{};
  const bool changed =
      !hasPreviousFrame ||
      ghost::Renderer::findDirtyTiles(previousFrame, currentFrame, dirty);
  if (!changed) return;

  display.clearBuffer();
  display.drawXBMP(0, 0, ghost::kDisplayWidth, ghost::kDisplayHeight,
                   currentFrame.data());

  if (hasPreviousFrame) {
    display.updateDisplayArea(dirty.x, dirty.y, dirty.width, dirty.height);
  } else {
    display.sendBuffer();
    hasPreviousFrame = true;
  }
  previousFrame = currentFrame;
}

void pollMotion(uint32_t nowMs) {
  if (!imuReady || nowMs - lastImuReadAt < kImuIntervalMs) return;
  lastImuReadAt = nowMs;

  ghost::ImuSample sample{};
  if (!imu.read(sample)) return;

  motionDetector.setInteractionLocked(stateMachine.motionLocked());
  ghost::MotionEvent event{};
  if (motionDetector.update(sample, nowMs, event)) {
    stateMachine.handleMotion(event, nowMs);
    deviceLink.sendMotion(event);
    serialLink.sendMotion(event);
  }
}

}  // namespace

void setup() {
  Serial.begin(115200);
  Serial.println(
      "GHOST.exe M1: send 0-9 to preview the ten reference expressions.");
  serialLink.begin();

  const bool i2cReady = ghost::kI2cSdaPin >= 0 && ghost::kI2cSclPin >= 0 &&
                        Wire.begin(ghost::kI2cSdaPin, ghost::kI2cSclPin);
  if (!i2cReady) {
    Serial.println("ERROR: I2C initialization failed; display and MPU disabled.");
  } else {
    Wire.setClock(400000);
    Wire.setTimeOut(5);
    logI2cDevices();

    display.setI2CAddress(ghost::kOledAddress << 1);
    if (!display.begin()) {
      Serial.println("ERROR: SSD1306 initialization failed.");
    } else {
      displayReady = true;
    }

    uint8_t identity68 = 0xFF;
    uint8_t identity69 = 0xFF;
    if (imu.begin(Wire, 0x68, &identity68)) {
      imuReady = true;
      Serial.printf("MPU-compatible IMU detected at 0x68 (WHO_AM_I=0x%02X).\n",
                    identity68);
    } else if (imu.begin(Wire, 0x69, &identity69)) {
      imuReady = true;
      Serial.printf(
          "MPU-compatible IMU detected at 0x69 (WHO_AM_I=0x%02X); check AD0 wiring.\n",
          identity69);
    } else {
      const uint8_t mpuIdentity =
          identity68 != 0xFF ? identity68 : identity69;
      if (mpuIdentity == 0xFF) {
        Serial.println(
            "WARN: I2C device ACKed but MPU identity read failed; motion disabled.");
      } else {
        Serial.printf(
            "WARN: I2C device reports WHO_AM_I=0x%02X, expected 0x68; motion disabled.\n",
            mpuIdentity);
      }
    }
  }
  stateMachine.setState(ghost::GhostState::Idle, ghost::Mood::Neutral,
                        millis());
  deviceLink.begin(millis());
}

void loop() {
  const uint32_t nowMs = millis();
  serialLink.loop(nowMs);
  deviceLink.loop(nowMs);
  pollMotion(nowMs);
  stateMachine.update(nowMs);
  updateDisplay(nowMs);
}
