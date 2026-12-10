#
# SPDX-License-Identifier: Apache-2.0
#
# Build-time recheck of the private stock inputs. BoardConfig.mk already ran both checks at
# configuration time; the bytes and the vendor metadata can change before the copy rules run, so every
# installed stock file also depends on a stamp that runs them again:
#   check-stock-files.py ... -- <FYT_STOCK_FILES>   every installed file is hashed by the verifier
#   verify-files.py --unit <unit> [--bluetooth-path-a] --stock-build <value>
# A failing check (file not covered, missing file, UNSET hash, wrong bytes) fails the build before
# installation.
#

LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_DEVICE),ums512_1h10)

FYT_PRIVATE_INPUTS_STAMP := $(call intermediates-dir-for,PACKAGING,fyt_private_inputs)/verified.stamp
FYT_PRIVATE_INPUT_SOURCES := $(foreach f,$(FYT_STOCK_FILES),$(FYT_STOCK_FILES_DIR)/vendor/$(f))

$(FYT_PRIVATE_INPUTS_STAMP): PRIVATE_COVERAGE := $(FYT_CHECK_STOCK_FILES_CMD)
$(FYT_PRIVATE_INPUTS_STAMP): PRIVATE_VERIFY := $(FYT_VENDOR_VERIFY_CMD)
$(FYT_PRIVATE_INPUTS_STAMP): $(FYT_VENDOR_VERIFY) $(FYT_VENDOR_CONTRACT) $(FYT_CHECK_STOCK_FILES) \
        $(FYT_UNIT_VENDOR_DIR)/private-inputs.json $(FYT_PRIVATE_INPUT_SOURCES)
	$(hide) rm -f $@
	$(hide) $(PRIVATE_COVERAGE)
	$(hide) $(PRIVATE_VERIFY)
	$(hide) mkdir -p $(dir $@) && touch $@

$(foreach f,$(FYT_STOCK_FILES),$(eval $(TARGET_OUT_VENDOR)/$(f): $(FYT_PRIVATE_INPUTS_STAMP)))

endif
