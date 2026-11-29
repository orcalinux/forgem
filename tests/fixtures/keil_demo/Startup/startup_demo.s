; Minimal armasm-syntax test input (hand-written for the importer test).
Stack_Size      EQU     0x400
                AREA    STACK, NOINIT, READWRITE, ALIGN=3
Stack_Mem       SPACE   Stack_Size
                PRESERVE8
                THUMB
                AREA    RESET, DATA, READONLY
                EXPORT  __Vectors
__Vectors       DCD     Stack_Mem + Stack_Size
                END
