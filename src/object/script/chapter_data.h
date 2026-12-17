.include "src/config/config.inc"
.base BSL
.bank 14 slot 0
.org 0
; Stable location for the encoder to adapt the window timings to the
; user's media without needing WLA on the conversion machine.
.section "Super Don Quix-Ote records" force
cpSignature:
  .db "SDQPLAY1"
cpData:
  .incbin "build/q-records.bin"
.ends
