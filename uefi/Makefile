# Linux x86_64 GNU-EFI cross build. Override paths for other distributions.
CC := gcc
LD := ld
OBJCOPY := objcopy
EFI_INC ?= /usr/include/efi
EFI_LIB ?= /usr/lib
CFLAGS := -I$(EFI_INC) -I$(EFI_INC)/x86_64 -I$(EFI_INC)/protocol -fpic -ffreestanding -fshort-wchar -mno-red-zone -fno-stack-protector -fno-strict-aliasing -DEFI_FUNCTION_WRAPPER -Wall -Wextra -Werror
LDFLAGS := -nostdlib -znocombreloc -T $(EFI_LIB)/elf_x86_64_efi.lds -shared -Bsymbolic -L$(EFI_LIB)
SECTIONS := -j .text -j .sdata -j .data -j .dynamic -j .dynsym -j .rel -j .rela -j .reloc

.PHONY: all clean
all: build/probe.efi build/probe-sim.efi
build:
	mkdir -p $@
build/probe.o: probe.c | build
	$(CC) $(CFLAGS) -c $< -o $@
build/probe-sim.o: probe.c | build
	$(CC) $(CFLAGS) -DLABKVM_SIM_SHUTDOWN -c $< -o $@
build/%.so: build/%.o
	$(LD) $(LDFLAGS) $(EFI_LIB)/crt0-efi-x86_64.o $< -lefi -lgnuefi -o $@
build/%.efi: build/%.so
	$(OBJCOPY) $(SECTIONS) --target=efi-app-x86_64 $< $@
clean:
	rm -rf build
