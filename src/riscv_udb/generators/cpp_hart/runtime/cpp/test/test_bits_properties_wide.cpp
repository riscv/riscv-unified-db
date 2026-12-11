// Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
// SPDX-License-Identifier: BSD-3-Clause-Clear
#include "bits_property.hpp"

TEST_CASE("Native Bits legacy unsigned width 64", "[bits][native][legacy]") {
  bits_test::legacy_width<64>();
}
TEST_CASE("Native Bits legacy unsigned width 128", "[bits][native][legacy]") {
  bits_test::legacy_width<128>();
}
