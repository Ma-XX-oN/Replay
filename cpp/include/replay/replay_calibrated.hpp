/**
 * @file replay_calibrated.hpp
 * @author Adrian Hawryluk (adrianh.bsc@gmail.com)
 * @brief The facts calibration measured for this view's toolchain.
 * @version 0.1
 * @date 2026-12-31
 * @copyright Copyright (c) 2026
 *
 * ## Overview
 *
 * - `REPLAY_CALIBRATION`
 *
 *   Names the header calibrate.py wrote for the view, which this includes.
 *
 * - `calibration::result_where`, `calibration::by_address`
 *
 *   Its tables, in the implementation view (calibrate.py).
 */

#pragma once

// calibrate.py, REPLAY.md "C++ objects and constructors", Calibration.
#ifdef REPLAY_CALIBRATION
#include REPLAY_CALIBRATION
#else
#error "a view is compiled with the header its calibration wrote, which REPLAY_CALIBRATION names"
#endif
