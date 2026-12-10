#
# SPDX-License-Identifier: Apache-2.0
#
# Fail-closed make helpers shared by fyt-unit.mk, fyt-options.mk and BoardConfig.mk.
#
# Each helper is a no-op when expanded without an argument, so tools that expand every variable
# (tools/check-android-device.py) do not trip the $(error) inside it. That host evaluator does not
# model $(call), $(origin) or $(shell); checks that need them are written with these helpers or
# inside `ifeq ($(FYT_HAVE_SHELL),ok)`, and tests/test_make_gates.py runs them under GNU make.
#

ifndef FYT_HELPERS_MK_INCLUDED
FYT_HELPERS_MK_INCLUDED := true

# `ok` under Kati and GNU make; empty in host evaluators without $(shell).
FYT_HAVE_SHELL := $(shell echo ok)

# $(call fyt-require-bool,VAR): VAR set in a makefile (not env/command line) to true or false.
fyt-require-bool = $(if $(1),$(strip \
  $(if $(filter file override,$(origin $(1))),,\
    $(error fyt: $(1) must be set with := in lineage_ums512_1h10.mk (origin: $(origin $(1))))) \
  $(if $(filter true false,$($(1))),,\
    $(error fyt: $(1) must be true or false, got '$($(1))'))))

# $(call fyt-require-defined,VAR): VAR set in a makefile (may be empty).
fyt-require-defined = $(if $(1),$(strip \
  $(if $(filter file override,$(origin $(1))),,\
    $(error fyt: $(1) must be set with := in lineage_ums512_1h10.mk (origin: $(origin $(1)))))))

# $(call fyt-require-origin,VAR,ALLOWED-ORIGINS,WHY): fail unless $(origin VAR) is one of them.
fyt-require-origin = $(if $(1),$(if $(filter $(2),$(origin $(1))),,\
  $(error fyt: $(1) has origin '$(origin $(1))' ($(3)))))

# $(call fyt-require-file,PATH,WHY) / $(call fyt-require-dir,PATH,WHY): fail when missing.
fyt-require-file = $(if $(1),$(if $(wildcard $(1)),,$(error fyt: missing file $(1) ($(2)))))
fyt-require-dir = $(if $(1),$(if $(wildcard $(1)/.),,$(error fyt: missing directory $(1) ($(2)))))

# $(call fyt-require-empty,VAR,WHY): a package list that its gate leaves off must be empty.
fyt-require-empty = $(if $(1),$(if $(strip $($(1))),$(error fyt: $(1) must be empty ($(2)))))

# $(call fyt-streq,A,B): non-empty when the stripped strings are equal (empty strings included).
fyt-streq = $(and $(findstring x$(strip $(1))y,x$(strip $(2))y),$(findstring x$(strip $(2))y,x$(strip $(1))y))

# $(call fyt-options-snapshot,VARS): one string holding every VAR=value, for before/after checks.
fyt-options-snapshot = $(foreach v,$(1),[$(v)=$(strip $($(v)))])

# $(call fyt-run-check,WHAT,COMMAND): run COMMAND through $(shell); fail with its output unless it
# exits 0. Only expanded under `ifeq ($(FYT_HAVE_SHELL),ok)`.
fyt-run-check = $(if $(1),$(if $(filter FYT_CHECK_OK,$(lastword $(shell $(2) >/dev/null 2>&1 && echo FYT_CHECK_OK))),,\
  $(error fyt: $(1) failed: $(shell $(2) 2>&1))))

endif # FYT_HELPERS_MK_INCLUDED
