"""The numbers in keyrics/keyrics.h, where the messages are explained. A test checks that both files agree."""
from enum import IntEnum

REPORT_SIZE = 32
COMMAND = 0xF0


class Cmd(IntEnum):
    LEVELS = 0x01
    STATUS = 0x02
    SHOW = 0x03
    HIDE = 0x04
    WORD = 0x05
    FORGET_WORD = 0x06
    LOOK = 0x10
    RIPPLE = 0x11
    WORDS_OVER_BARS = 0x12


class Mode(IntEnum):
    OFF = 0
    BARS = 1
    LYRICS = 2
