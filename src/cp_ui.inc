; Super Don Quix-Ote keeps all eight background palettes available for the film.
; The first 544 bytes of the OAM asset hide every sprite and set the size bits.
; Its trailing records are fixed layouts used by the HUD, menus and cues.
.include "build/cp-ui/layout.inc"

cp.ui.init:
  php
  rep #$31
  stz.w cp.ui.layout
  sep #$20
  ; core.oam.clearAll fills the upload flag with the same byte as the
  ; entries. Don't let core.oam.play wipe our persistent layout on tick 1.
  stz.w GLOBAL.oamUploadFlag
  stz.w GLOBAL.oamClearFlag
  lda #OBJSEL_BASE_C000 | OBJSEL_SPRITES_8X8_16X16
  sta.w ObjSel
  lda.w MainScreen
  ora #T_OBJ_ENABLE
  sta.w MainScreen

  ; Both MSU pattern tables end before $c000. Upload the tile atlas and
  ; six color variants using the same forced-blank DMA queue as the video.
  tsx
  lda #DMA_TRANSFER.VRAM
  pha
  pea cp.ui.tiles
  lda #:cp.ui.tiles
  pha
  pea $c000
  pea cp.ui.tiles.end-cp.ui.tiles
  jsr core.dma.registerTransfer
  txs

  lda #DMA_TRANSFER.CGRAM
  pha
  pea cp.ui.colors
  lda #:cp.ui.colors
  pha
  pea $0100
  pea cp.ui.colors.end-cp.ui.colors
  jsr core.dma.registerTransfer
  txs

  ; Initialize all 128 Y positions and both size/X bits per OBJ. Subsequent
  ; frames change the low table only, leaving unused objects off screen.
  lda #DMA_TRANSFER.OAM
  pha
  pea cp.ui.oam
  lda #:cp.ui.oam
  pha
  pea 0
  pea 544
  jsr core.dma.registerTransfer
  txs
  plp
  rts

cp.ui.draw:
  php
  rep #$31
  jsr cp.ui.which
  cmp.w cp.ui.layout
  bne cp.ui.replace
  ; Preserve the previous OAM on the PPU between changes. Neither the score
  ; nor the segment count needs to be recomputed at the display refresh rate.
  lda.w cpScore
  cmp.w cp.ui.scoreCache
  bne cp.ui.values
  lda.w cpLives
  xba
  ora.w cpRoom
  cmp.w cp.ui.roomLives
  bne cp.ui.values
  lda.w cpTimer
  xba
  ora.w cpMeter
  cmp.w cp.ui.gauge
  bne cp.ui.values
  plp
  rts

cp.ui.replace:
  sta.w cp.ui.layout
  tax
  ldy #0
  ; Copy four OBJs per iteration. The bank register points at WRAM.
- lda.l cp.ui.oam+0,x
  sta.w GLOBAL.oamBuffer&$ffff+0,y
  lda.l cp.ui.oam+2,x
  sta.w GLOBAL.oamBuffer&$ffff+2,y
  lda.l cp.ui.oam+4,x
  sta.w GLOBAL.oamBuffer&$ffff+4,y
  lda.l cp.ui.oam+6,x
  sta.w GLOBAL.oamBuffer&$ffff+6,y
  lda.l cp.ui.oam+8,x
  sta.w GLOBAL.oamBuffer&$ffff+8,y
  lda.l cp.ui.oam+10,x
  sta.w GLOBAL.oamBuffer&$ffff+10,y
  lda.l cp.ui.oam+12,x
  sta.w GLOBAL.oamBuffer&$ffff+12,y
  lda.l cp.ui.oam+14,x
  sta.w GLOBAL.oamBuffer&$ffff+14,y
  txa
  clc
  adc #16
  tax
  tya
  clc
  adc #16
  tay
  cpy #CPUI.SIZE
  bcc -

cp.ui.values:
  lda.w cpScore
  sta.w cp.ui.scoreCache
  lda.w cpLives
  xba
  ora.w cpRoom
  sta.w cp.ui.roomLives
  lda.w cpTimer
  xba
  ora.w cpMeter
  sta.w cp.ui.gauge
  ; Gameplay templates share the same room, score and life positions.
  lda.w cp.ui.layout
  cmp #CPUI.IDLE
  bcc cp.ui.upload
  jsr cp.ui.header
  lda.w cp.ui.layout
  cmp #CPUI.CONTINUE
  bne +
  lda.w cpTimer
  ldx #CPUI.TIMER
  jsr cp.ui.twoDigits
  bra cp.ui.upload
+ cmp #CPUI.UP
  bcc cp.ui.upload
  lda.w cpState
  cmp #2
  bne cp.ui.upload
  jsr cp.ui.meter

cp.ui.upload:
  sep #$20
  tsx
  lda #DMA_TRANSFER.OAM
  pha
  pea GLOBAL.oamBuffer
  lda #RAM
  pha
  pea 0
  pea CPUI.SIZE
  jsr core.dma.registerTransfer
  txs
  bcs +
    ; A full queue needs a retry even if the game is now paused.
    rep #$20
    stz.w cp.ui.layout
+ plp
  rts

; Return the byte offset of the desired OAM layout in A.
cp.ui.which:
  .ACCU 16
  lda.w cpState
  beq cp.ui.attract
  cmp #1
  beq cp.ui.title
  cmp #2
  beq cp.ui.play
  cmp #3
  beq cp.ui.miss
  cmp #4
  beq cp.ui.continue
  cmp #5
  beq cp.ui.win
  lda #CPUI.OVER
  rts
cp.ui.attract:
  lda #CPUI.ATTRACT
  rts
cp.ui.title:
  lda.w cpDifficulty
  asl a
  tax
  lda.l cp.ui.modes,x
  rts
cp.ui.continue:
  lda #CPUI.CONTINUE
  rts
cp.ui.win:
  lda #CPUI.WON
  rts
cp.ui.miss:
  lda.w cpCue
  asl a
  tax
  lda.l cp.ui.misses,x
  rts
cp.ui.play:
  lda.w cpPaused
  beq +
    lda #CPUI.PAUSE
    rts
+ lda.w cpCue
  beq cp.ui.feedback
  ldx.w cpDifficulty
  cpx #2
  beq cp.ui.feedback
  asl a
  tax
  lda.l cp.ui.cues,x
  rts
cp.ui.feedback:
  lda.w cpFlash
  beq cp.ui.noCue
  lda.w cpBonus
  beq +
    lda #CPUI.BONUS
    rts
+ lda #CPUI.GOOD
  rts
cp.ui.noCue:
  lda.w cpDifficulty
  asl a
  tax
  lda.l cp.ui.idle,x
  rts
cp.ui.idle:
  .dw CPUI.IDLE_ARCADE, CPUI.IDLE_ASSIST, CPUI.IDLE_EXPERT

cp.ui.modes:
  .dw CPUI.ARCADE, CPUI.ASSIST, CPUI.EXPERT
cp.ui.cues:
  .dw CPUI.IDLE, CPUI.UP, CPUI.DOWN, CPUI.LEFT, CPUI.RIGHT, CPUI.SWORD
cp.ui.misses:
  .dw CPUI.IDLE, CPUI.MISS_UP, CPUI.MISS_DOWN, CPUI.MISS_LEFT, CPUI.MISS_RIGHT, CPUI.MISS_SWORD

cp.ui.header:
  lda.w cpRoom
  ldx #CPUI.ROOM
  jsr cp.ui.twoDigits
  sep #$20
  ldy.w cpLives
  ldx #0
- lda #$3a                         ; unlit heart
  cpy #0
  beq +
    lda #$36                       ; ruby
    dey
+ sta.w GLOBAL.oamBuffer&$ffff+CPUI.LIVES+3,x
  inx
  inx
  inx
  inx
  cpx #16
  bcc -

  ; Points are stored in units of fifty. Split off the last two digits
  ; and draw the thousands, hundreds, tens and ones of the quotient.
  rep #$31
  lda.w cpScore
  lsr a
  pha
  sep #$20
  lda #CPUI.ZERO
  bcc +
    lda #CPUI.ZERO+5
+ sta.w GLOBAL.oamBuffer&$ffff+CPUI.SCORE+18
  rep #$31
  pla
  ldx #0
cp.ui.digit:
  ldy #CPUI.ZERO
- cmp.l cp.ui.places,x
  bcc +
  sbc.l cp.ui.places,x
  iny
  bra -
+ pha
  tya
  sep #$20
  sta.w GLOBAL.oamBuffer&$ffff+CPUI.SCORE+2,x
  rep #$31
  pla
  inx
  inx
  inx
  inx
  cpx #16
  bcc cp.ui.digit
  rts
cp.ui.places:
  .dw 1000, 0, 100, 0, 10, 0, 1, 0

cp.ui.twoDigits:
  ldy #CPUI.ZERO
- cmp #10
  bcc +
  sbc #10
  iny
  bra -
+ sep #$20
  clc
  adc #CPUI.ZERO
  sta.w GLOBAL.oamBuffer&$ffff+6,x
  tya
  sta.w GLOBAL.oamBuffer&$ffff+2,x
  rep #$31
  rts

; The meter is drawn as eight mirrored pairs. Its ends disappear inwards.
cp.ui.meter:
  sep #$20
  ldx #0
  ldy.w cpMeter
- lda #$3a
  cpy #0
  beq +
    dey
    lda.w cpMeter
    cmp #5
    lda #$34
    bcs +
      lda #$36
+ pha
  txa
  bit #4
  beq +
    pla
    ora #$40
    bra ++
+ pla
++ sta.w GLOBAL.oamBuffer&$ffff+CPUI.METER+3,x
  inx
  inx
  inx
  inx
  cpx #64
  bcc -
  rep #$31
  rts

.ACCU 16
.INDEX 16
