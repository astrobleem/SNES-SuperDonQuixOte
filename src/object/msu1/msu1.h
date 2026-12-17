.include "src/config/config.inc"

; Poll counts, independent of NMI (which may be disabled while seeking).
.define MSU1_SEEK_TIMEOUT $ffff
.define MSU1_DRAIN_TIMEOUT $2000 ; DATA_BUSY can start high until the first seek
.define MSU1_FRAME_RETRIES 8
.define MSU1_VIDEOMODE_THRESHOLD $0400
; Every other 30000/1001 source picture is displayed. Three refreshes
; transfer each frame, plus one idle tick on NTSC. The accumulator adds
; an occasional idle tick, tracking the source clock on either system.
.define MSU1_PHASE_NTSC   694 ; (60.09881 * 1001 / 15000 - 4) * 65536
.define MSU1_PHASE_PAL  22094 ; (50.00698 * 1001 / 15000 - 3) * 65536

.struct MSU1_FILE
  ID	ds 6
  TITLE ds 21
  BPP db
  FPS db
  CHAPTERCOUNT dw
  _padding db
  POINTER ds 4
.endst

.struct MSU1_CHAPTER
  ID	db
  FRAMECOUNT ds 3
  POINTER ds 4
.endst

.define MSU1_FILE.TITLE.LEN 21

.define MSU1.FRAMEBUFFER.TILESIZE 32 * 20 * 32 ; one pattern per visible cell
.define MSU1.FRAMEBUFFER.PALETTESIZE $80 * 2

.struct msu1Struct
  tmp ds 4            ; shared by pointer arithmetic and frame header reads
  frameRetries dw     ; must survive calls to _msu1SeekToFrame
  forceFrameSeek db
  audioReady db
  bpp	db
  fps db
  frameCount ds 3
  chapterCount dw
  currentFrame ds 3
  currentFramePointer ds 4
  currentChapter dw
  currentChapterPointer ds 4
  currentTrack dw
  nextChapter dw
  nextChapterScheduled db
  videoPlaying db
  paletteLength dw
  tilemapLength dw
  tilesLength dw
  framebuffer.1.obj ds 4
  framebuffer.1.tiles dw
  framebuffer.1.tilemap dw
  framebuffer.1.palette dw
  framebuffer.2.obj ds 4
  framebuffer.2.tiles dw
  framebuffer.2.tilemap dw
  framebuffer.2.palette dw
  framebuffer.current.pointer dw
  paused db
  frameBusy db        ; completed chunks of the hidden frame (0..2)
  cadenceHold db
  cadencePhase dw
  tileTransferOffset dw
  audioGraceFrames db
  videoMask ds 4
  videoMode db
  audioPending db
  audioResumePending db
.endst

;zp-vars
.enum 0
  iterator INSTANCEOF iteratorStruct
  this INSTANCEOF msu1Struct

zpLen ds 0
.ende

;object class static flags, default properties and zero page 
.define CLASS.FLAGS (OBJECT.FLAGS.Present | OBJECT.FLAGS.Singleton)
.define CLASS.PROPERTIES 0
.define CLASS.ZP_LENGTH zpLen

.ramsection "global msu1 vars" bank 0 slot 1
MSU1.GLOBAL.START ds 0

GLOBAL.currentFrame ds 3
GLOBAL.currentChapter dw
GLOBAL.videoPlaying db

MSU1.GLOBAL.END ds 0
.ends

.base BSL
.bank 0 slot 0

.Section "msu1HardwareString" superfree
msu1HardwareIdentifier:
	.db "S-MSU1"
msu1HardwareIdentifier.end:
.ends
