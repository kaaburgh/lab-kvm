# Linux x86_64 GNU-EFI cross build. Override paths for other distributions.
CC := gcc
LD := ld
OBJCOPY := objcopy
EFI_INC ?= /usr/include/efi
EFI_LIB ?= /usr/lib
# Match the installed libefi ABI. Debian 13 GNU-EFI 3.0.18 uses
# EFI_ABI_FLAGS=-DGNU_EFI_USE_MS_ABI; the flags stamp tracks rebuilds.
EFI_ABI_FLAGS ?= -DEFI_FUNCTION_WRAPPER
CFLAGS := -I$(EFI_INC) -I$(EFI_INC)/x86_64 -I$(EFI_INC)/protocol -fpic -ffreestanding -fshort-wchar -mno-red-zone -fno-stack-protector -fno-strict-aliasing $(EFI_ABI_FLAGS) -Wall -Wextra -Werror
LDFLAGS := -nostdlib -znocombreloc -T $(EFI_LIB)/elf_x86_64_efi.lds -shared -Bsymbolic -L$(EFI_LIB)
SECTIONS := -j .text -j .sdata -j .data -j .rodata -j .dynamic -j .dynsym -j .rel -j .rela -j .reloc

.PHONY: all clean
all: build/probe.efi build/probe-sim.efi
build:
	mkdir -p $@
# Track GNU-EFI compile/link/objcopy settings without rebuilding unchanged
# objects. FORCE runs the comparison; only changed content updates mtime.
.PHONY: FORCE
FORCE:
build/.gnu-efi-flags: FORCE | build
	@printf '%s\n' '$(CC)' '$(LD)' '$(OBJCOPY)' '$(CFLAGS)' '$(LDFLAGS)' '$(SECTIONS)' > $@.tmp
	@cmp -s $@.tmp $@ && rm -f $@.tmp || mv -f $@.tmp $@
build/probe.o: probe.c build/.gnu-efi-flags | build
	$(CC) $(CFLAGS) -c $< -o $@
build/probe-sim.o: probe.c build/.gnu-efi-flags | build
	$(CC) $(CFLAGS) -DLABKVM_SIM_SHUTDOWN -c $< -o $@
build/%.so: build/%.o build/.gnu-efi-flags
	$(LD) $(LDFLAGS) $(EFI_LIB)/crt0-efi-x86_64.o $< -lefi -lgnuefi -o $@
build/%.efi: build/%.so
	$(OBJCOPY) $(SECTIONS) --target=efi-app-x86_64 $< $@
clean:
	rm -rf build

# Native PE/COFF helper: also cross-builds from Apple Silicon using LLVM.
CLANG ?= clang
LLD_LINK ?= lld-link
NATIVE_FLAGS := --target=x86_64-pc-windows-msvc -std=c11 -Os -ffreestanding -fno-builtin -fno-stack-protector -fshort-wchar -mno-red-zone -fno-asynchronous-unwind-tables -Wall -Wextra -Werror
NATIVE_CPPFLAGS ?=
NATIVE_EJECT_SIM_FLAGS := -DLABKVM_QEMU_EJECT_TEST
NATIVE_EJECT_RETURN_FLAGS := $(NATIVE_EJECT_SIM_FLAGS) -DLABKVM_QEMU_EJECT_RETURN
# All native objects share this stamp, including simulator-only variants.
build/.native-compile-flags: FORCE | build
	@printf '%s\n' '$(CLANG)' '$(NATIVE_FLAGS)' '$(NATIVE_CPPFLAGS)' '$(NATIVE_EJECT_SIM_FLAGS)' '$(NATIVE_EJECT_RETURN_FLAGS)' > $@.tmp
	@cmp -s $@.tmp $@ && rm -f $@.tmp || mv -f $@.tmp $@
NATIVE_LINK_FLAGS := /Brepro /subsystem:efi_application /entry:efi_main /nodefaultlib /machine:x64 /dynamicbase /fixed:no
# Relink existing objects when the native linker recipe changes.
build/.native-link-flags: FORCE | build
	@printf '%s\n' '$(LLD_LINK)' '$(NATIVE_LINK_FLAGS)' > $@.tmp
	@cmp -s $@.tmp $@ && rm -f $@.tmp || mv -f $@.tmp $@
.PHONY: eject test-eject
eject: build/eject.efi
build/eject.obj: eject.c efi_abi.h target_identity.h build/.native-compile-flags | build
	$(CLANG) $(NATIVE_FLAGS) $(NATIVE_CPPFLAGS) -c $< -o $@
build/eject.efi: build/eject.obj build/.native-link-flags
	$(LLD_LINK) $(NATIVE_LINK_FLAGS) /out:$@ $<
test-eject: | build
	$(CC) -std=c11 -DLABKVM_HOST_TEST -fshort-wchar -Wall -Wextra -Werror -g -fsanitize=address,undefined eject.c ../tests/test_eject.c -I. -o build/test-eject
	./build/test-eject

# QEMU-only variants, deliberately excluded from release/artifact paths.
.PHONY: eject-sim
eject-sim: build/probe-eject-sim.efi build/eject-sim.efi
build/probe-eject-sim.o: probe.c build/.gnu-efi-flags | build
	$(CC) $(CFLAGS) -DLABKVM_SIM_EJECT -c $< -o $@
build/eject-sim.obj: eject.c efi_abi.h target_identity.h build/.native-compile-flags | build
	$(CLANG) $(NATIVE_FLAGS) $(NATIVE_CPPFLAGS) $(NATIVE_EJECT_SIM_FLAGS) -c $< -o $@
build/eject-sim.efi: build/eject-sim.obj build/.native-link-flags
	$(LLD_LINK) $(NATIVE_LINK_FLAGS) /out:$@ $<

.PHONY: session-sim
session-sim: build/session_sim.efi build/eject-return-sim.efi
build/session_sim.o: session_sim.c build/.gnu-efi-flags | build
	$(CC) $(CFLAGS) -c $< -o $@
build/eject-return-sim.obj: eject.c efi_abi.h target_identity.h build/.native-compile-flags | build
	$(CLANG) $(NATIVE_FLAGS) $(NATIVE_CPPFLAGS) $(NATIVE_EJECT_RETURN_FLAGS) -c $< -o $@
build/eject-return-sim.efi: build/eject-return-sim.obj build/.native-link-flags
	$(LLD_LINK) $(NATIVE_LINK_FLAGS) /out:$@ $<

.PHONY: runner runner-sim
runner: build/session.efi
build/session.o: session.c efi_abi.h target_identity.h build/.gnu-efi-flags | build
	$(CC) $(CFLAGS) -c $< -o $@
runner-sim: build/session-runner-sim.efi
build/session-runner-sim.o: session.c efi_abi.h target_identity.h build/.gnu-efi-flags | build
	$(CC) $(CFLAGS) -DLABKVM_QEMU_EJECT_TEST -DLABKVM_SESSION_SIM -c $< -o $@

# Only built by the feedback simulation, after reading the first result.
build/probe-feedback.o: probe.c build/.gnu-efi-flags | build
	$(CC) $(CFLAGS) -DLABKVM_PROBE_FEEDBACK -c $< -o $@

# Simulator-only library uses QEMU USB identity. Never uploaded.
build/payload-native-sim.obj: payload.c payload.h efi_abi.h target_identity.h build/.native-compile-flags | build
	$(CLANG) $(NATIVE_FLAGS) $(NATIVE_CPPFLAGS) $(NATIVE_EJECT_SIM_FLAGS) -c $< -o $@
build/probe-native-sim.obj: probe_native.c payload.h efi_abi.h build/.native-compile-flags | build
	$(CLANG) $(NATIVE_FLAGS) $(NATIVE_CPPFLAGS) -c $< -o $@
build/probe-native-sim.efi: build/payload-native-sim.obj build/probe-native-sim.obj build/.native-link-flags
	$(LLD_LINK) $(NATIVE_LINK_FLAGS) /out:$@ $(filter %.obj,$^)

.PHONY: test-native-payload
test-native-payload: | build
	$(CC) -std=c11 -DLABKVM_HOST_TEST -fshort-wchar -Wall -Wextra -Werror -g -fsanitize=address,undefined payload.c ../tests/test_payload.c -I. -o build/test-native-payload
	./build/test-native-payload
