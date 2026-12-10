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
# Include guards (FYT_HELPERS_MK_INCLUDED, FYT_UNIT_LOADED, FYT_OPTIONS_MK_INCLUDED) are tested only
# after their origin is checked: `undefined` (first include) or `file` (set by the guarded file
# itself). A guard from the environment, the command line or an `override` would otherwise skip the
# whole file and every check in it. The check is written without helpers because it runs before they
# exist; host evaluators that do not model $(origin) expand it to nothing.
#

$(if $(filter-out undefined file,$(origin FYT_HELPERS_MK_INCLUDED)),$(error fyt: include guard FYT_HELPERS_MK_INCLUDED has origin '$(origin FYT_HELPERS_MK_INCLUDED)'; only fyt-helpers.mk may set it))
ifndef FYT_HELPERS_MK_INCLUDED
FYT_HELPERS_MK_INCLUDED := true

# `ok` under Kati and GNU make; empty in host evaluators without $(shell). `override` so that a
# command-line or environment FYT_HAVE_SHELL cannot switch off the $(shell) checks.
override FYT_HAVE_SHELL := $(shell echo ok)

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

# $(call fyt-unit-name-residue,NAME): NAME with every [a-z0-9-] character removed; empty for a valid
# unit name's character set (the length and leading/trailing '-' are checked by fyt-unit.mk).
FYT_UNIT_NAME_CHARS := a b c d e f g h i j k l m n o p q r s t u v w x y z 0 1 2 3 4 5 6 7 8 9 -
fyt-strip-chars = $(if $(2),$(call fyt-strip-chars,$(subst $(firstword $(2)),,$(1)),$(wordlist 2,$(words $(2)),$(2))),$(1))
fyt-unit-name-residue = $(call fyt-strip-chars,$(1),$(FYT_UNIT_NAME_CHARS))

# A command-line or environment definition of a helper (or of its character list) would win over the
# definitions above and turn every check written with it into a no-op. Written without the helpers.
$(foreach f,fyt-require-bool fyt-require-defined fyt-require-origin fyt-require-file fyt-require-dir \
    fyt-require-empty fyt-streq fyt-options-snapshot fyt-run-check fyt-strip-chars fyt-unit-name-residue \
    FYT_UNIT_NAME_CHARS,$(if $(filter-out file,$(origin $(f))),$(error fyt: helper $(f) has origin '$(origin $(f))'; only fyt-helpers.mk may define it)))

endif # FYT_HELPERS_MK_INCLUDED
