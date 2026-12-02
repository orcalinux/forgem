# Registered command reference

Generated from the production registry on December 1, 2026 by `scripts/gen_commands_doc.py`.
These are default shortcuts; Ctrl+Alt+K opens searchable, conflict-checked customization.
Ctrl+Shift+P searches commands. Actions enable according to project, editor and debugger
context. See the packaged guides for prerequisites.

| Stable ID | Command | Default shortcut | Category | Help topic |
|---|---|---|---|---|
| `file.new` | New Project… | Ctrl+Shift+N | File | [workspace](../user-guide/workspace.md) |
| `file.new_file` | New File… | Ctrl+N | File | [workspace](../user-guide/workspace.md) |
| `file.open` | Open Project… | Ctrl+Shift+O | File | [workspace](../user-guide/workspace.md) |
| `file.import` | Import .uvprojx… | — | File | [workspace](../user-guide/workspace.md) |
| `file.open_file` | Open File… | Ctrl+O | File | [workspace](../user-guide/workspace.md) |
| `file.save` | Save | Ctrl+S | File | [workspace](../user-guide/workspace.md) |
| `file.save_all` | Save All | Ctrl+Shift+S | File | [workspace](../user-guide/workspace.md) |
| `file.close` | Close Project | — | File | [workspace](../user-guide/workspace.md) |
| `file.close_file` | Close File | Ctrl+W | File | [workspace](../user-guide/workspace.md) |
| `file.close_others` | Close Other Files | — | File | [workspace](../user-guide/workspace.md) |
| `file.close_saved` | Close Saved Files | — | File | [workspace](../user-guide/workspace.md) |
| `file.close_all` | Close All Files | Ctrl+Shift+W | File | [workspace](../user-guide/workspace.md) |
| `file.close_left` | Close Files to the Left | — | File | [workspace](../user-guide/workspace.md) |
| `file.close_right` | Close Files to the Right | — | File | [workspace](../user-guide/workspace.md) |
| `file.reopen` | Reopen Closed File | Ctrl+Shift+T | File | [workspace](../user-guide/workspace.md) |
| `file.copy_path` | Copy File Path | — | File | [workspace](../user-guide/workspace.md) |
| `file.copy_relative` | Copy Relative Path | — | File | [workspace](../user-guide/workspace.md) |
| `file.reveal_file` | Reveal in Project Explorer | — | File | [workspace](../user-guide/workspace.md) |
| `file.open_dir` | Open Containing Directory | — | File | [workspace](../user-guide/workspace.md) |
| `file.quit` | Quit | — | File | [workspace](../user-guide/workspace.md) |
| `edit.undo` | Undo | Ctrl+Z | Edit | [workspace](../user-guide/workspace.md) |
| `edit.redo` | Redo | Ctrl+Y | Edit | [workspace](../user-guide/workspace.md) |
| `edit.cut` | Cut | Ctrl+X | Edit | [workspace](../user-guide/workspace.md) |
| `edit.copy` | Copy | Ctrl+C | Edit | [workspace](../user-guide/workspace.md) |
| `edit.paste` | Paste | Ctrl+V | Edit | [workspace](../user-guide/workspace.md) |
| `edit.find` | Find… | Ctrl+F | Edit | [workspace](../user-guide/workspace.md) |
| `edit.replace` | Replace… | Ctrl+H | Edit | [workspace](../user-guide/workspace.md) |
| `edit.find_next` | Find Next | F3 | Edit | [workspace](../user-guide/workspace.md) |
| `edit.find_prev` | Find Previous | Shift+F3 | Edit | [workspace](../user-guide/workspace.md) |
| `edit.find_in_files` | Find in Files… | Ctrl+Shift+F | Edit | [workspace](../user-guide/workspace.md) |
| `edit.replace_in_files` | Replace in Files… | Ctrl+Shift+H | Edit | [workspace](../user-guide/workspace.md) |
| `edit.next_tab` | Next File Tab | Ctrl+Tab | Edit | [workspace](../user-guide/workspace.md) |
| `edit.prev_tab` | Previous File Tab | Ctrl+Shift+Tab | Edit | [workspace](../user-guide/workspace.md) |
| `edit.goto` | Go to Line… | Ctrl+G | Edit | [workspace](../user-guide/workspace.md) |
| `edit.complete` | Code Suggestions | Ctrl+Space, Meta+Space | Edit | [workspace](../user-guide/workspace.md) |
| `edit.goto_def` | Go to Definition | F12 | Edit | [workspace](../user-guide/workspace.md) |
| `edit.go_back` | Go Back | Alt+Left | Edit | [workspace](../user-guide/workspace.md) |
| `edit.go_forward` | Go Forward | Alt+Right | Edit | [workspace](../user-guide/workspace.md) |
| `edit.comment` | Toggle Comment | Ctrl+/ | Edit | [workspace](../user-guide/workspace.md) |
| `edit.duplicate` | Duplicate Line or Selection ¹ | Ctrl+D | Edit | [workspace](../user-guide/workspace.md) |
| `edit.line_up` | Move Line Up ¹ | Alt+Up | Edit | [workspace](../user-guide/workspace.md) |
| `edit.line_down` | Move Line Down ¹ | Alt+Down | Edit | [workspace](../user-guide/workspace.md) |
| `edit.delete_line` | Delete Line ¹ | Ctrl+Shift+K | Edit | [workspace](../user-guide/workspace.md) |
| `edit.indent` | Indent Lines ¹ | Ctrl+] | Edit | [workspace](../user-guide/workspace.md) |
| `edit.outdent` | Outdent Lines ¹ | Ctrl+[ | Edit | [workspace](../user-guide/workspace.md) |
| `edit.bracket` | Go to Matching Bracket ¹ | Ctrl+Shift+M | Edit | [workspace](../user-guide/workspace.md) |
| `edit.fold` | Fold ¹ | Ctrl+Alt+[ | Edit | [workspace](../user-guide/workspace.md) |
| `edit.unfold` | Unfold ¹ | Ctrl+Alt+] | Edit | [workspace](../user-guide/workspace.md) |
| `edit.fold_all` | Fold All ¹ | Ctrl+K, Ctrl+0 | Edit | [workspace](../user-guide/workspace.md) |
| `edit.unfold_all` | Unfold All ¹ | Ctrl+K, Ctrl+J | Edit | [workspace](../user-guide/workspace.md) |
| `edit.cursor_above` | Add Cursor Above ¹ | Alt+Shift+Up, Ctrl+Alt+Up | Edit | [workspace](../user-guide/workspace.md) |
| `edit.cursor_below` | Add Cursor Below ¹ | Alt+Shift+Down, Ctrl+Alt+Down | Edit | [workspace](../user-guide/workspace.md) |
| `edit.next_occurrence` | Add Next Occurrence ¹ | Alt+J | Edit | [workspace](../user-guide/workspace.md) |
| `edit.all_occurrences` | Select All Occurrences ¹ | Ctrl+Alt+Shift+J | Edit | [workspace](../user-guide/workspace.md) |
| `project.add_files` | Add Files… | — | Project | [getting-started](../getting-started/index.md) |
| `project.add_group` | New Group… | — | Project | [getting-started](../getting-started/index.md) |
| `project.options` | Project Options… | Alt+F7 | Project | [getting-started](../getting-started/index.md) |
| `project.add_target` | Add Target… | — | Project | [getting-started](../getting-started/index.md) |
| `project.makefile` | Generate Makefile… | — | Project | [getting-started](../getting-started/index.md) |
| `project.capabilities` | Target Capabilities | — | Project | [getting-started](../getting-started/index.md) |
| `build.build` | Build | F7 | Build | [memory-analysis](../user-guide/firmware-analysis.md) |
| `build.rebuild` | Rebuild All | Ctrl+Alt+F7 | Build | [memory-analysis](../user-guide/firmware-analysis.md) |
| `build.clean` | Clean | — | Build | [memory-analysis](../user-guide/firmware-analysis.md) |
| `build.stop_build` | Stop Build | — | Build | [memory-analysis](../user-guide/firmware-analysis.md) |
| `build.download` | Download to Board | F8 | Build | [memory-analysis](../user-guide/firmware-analysis.md) |
| `build.erase` | Erase Chip | — | Build | [memory-analysis](../user-guide/firmware-analysis.md) |
| `build.reset_board` | Reset Board | — | Build | [memory-analysis](../user-guide/firmware-analysis.md) |
| `build.analysis` | Firmware Memory Analysis… | Ctrl+Alt+M | Build | [memory-analysis](../user-guide/firmware-analysis.md) |
| `debug.debug` | Start Debugging | Ctrl+F5 | Debug | [debugging](../user-guide/debugging.md) |
| `debug.simulate` | Start in Simulator | Ctrl+Shift+F5 | Debug | [debugging](../user-guide/debugging.md) |
| `debug.run` | Run | F5 | Debug | [debugging](../user-guide/debugging.md) |
| `debug.halt` | Halt | Shift+F5 | Debug | [debugging](../user-guide/debugging.md) |
| `debug.step_over` | Step Over | F10 | Debug | [debugging](../user-guide/debugging.md) |
| `debug.step_into` | Step Into | F11 | Debug | [debugging](../user-guide/debugging.md) |
| `debug.step_out` | Step Out | Shift+F11 | Debug | [debugging](../user-guide/debugging.md) |
| `debug.step_insn` | Step Into Instruction | — | Debug | [debugging](../user-guide/debugging.md) |
| `debug.next_insn` | Step Over Instruction | — | Debug | [debugging](../user-guide/debugging.md) |
| `debug.disassembly` | Disassembly | — | Debug | [debugging](../user-guide/debugging.md) |
| `debug.reset_target` | Reset Target | — | Debug | [debugging](../user-guide/debugging.md) |
| `debug.toggle_bp` | Toggle Breakpoint | F9 | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.clear_bps` | Remove All Breakpoints… | — | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.enable_bp` | Enable/Disable Breakpoint | Ctrl+F9 | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.bp_properties` | Breakpoint Properties… | — | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.run_to_cursor` | Run to Cursor | Ctrl+F10 | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.bp_add` | Add Breakpoint… | — | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.bp_edit` | Edit Selected Breakpoint… | — | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.bp_remove` | Remove Selected Breakpoints | — | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.bp_enable_all` | Enable All Breakpoints | — | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.bp_disable_all` | Disable All Breakpoints | — | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.bp_navigate` | Navigate to Source | — | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.bp_copy` | Copy Breakpoint Location | — | Debug | [breakpoints](../user-guide/breakpoints.md) |
| `debug.rtos` | RTOS Tasks | — | Debug | [debugging](../user-guide/debugging.md) |
| `debug.analyzer` | Logic Analyzer | Ctrl+Shift+L | Debug | [debugging](../user-guide/debugging.md) |
| `debug.rtos_live` | RTOS Live Graphs | — | Debug | [debugging](../user-guide/debugging.md) |
| `view.theme` | Switch Light/Dark Theme | Ctrl+Alt+T | View | [appearance](../tutorials/customize.md) |
| `view.reset_layout` | Reset Layout to Default | — | View | [workspace](../user-guide/workspace.md) |
| `view.commands` | Command Palette… | Ctrl+Shift+P | View | [workspace](../user-guide/workspace.md) |
| `view.zoom_in` | Zoom In | Ctrl++, Ctrl+= | View | [workspace](../user-guide/workspace.md) |
| `view.zoom_out` | Zoom Out | Ctrl+- | View | [workspace](../user-guide/workspace.md) |
| `view.zoom_reset` | Reset Zoom | Ctrl+0 | View | [workspace](../user-guide/workspace.md) |
| `view.word_wrap` | Word Wrap | Alt+Z | View | [workspace](../user-guide/workspace.md) |
| `view.whitespace` | Show Whitespace | — | View | [workspace](../user-guide/workspace.md) |
| `view.minimap` | Minimap | — | View | [workspace](../user-guide/workspace.md) |
| `tools.settings` | Preferences… | Ctrl+, | Tools | [preferences](../user-guide/preferences.md) |
| `tools.packs` | Device Packs… | — | Tools | [getting-started](../getting-started/index.md) |
| `tools.tools` | Tool Manager… | — | Tools | [tools](../user-guide/tools.md) |
| `tools.install_sim` | Simulator Manager… | — | Tools | [tools](../user-guide/tools.md) |
| `tools.check` | Check Project | — | Tools | [getting-started](../getting-started/index.md) |
| `tools.check_board` | Check Project on Board | — | Tools | [getting-started](../getting-started/index.md) |
| `tools.shortcuts` | Keyboard Shortcuts… | Ctrl+Alt+K | Tools | [shortcuts](../user-guide/keyboard-shortcuts.md) |
| `help.help` | Getting Started | F1 | Help | [getting-started](../getting-started/index.md) |
| `help.guide` | User Guide | — | Help | [getting-started](../getting-started/index.md) |
| `help.debug_help` | Debugging Guide | — | Help | [getting-started](../getting-started/index.md) |
| `help.logic_help` | Logic Analyzer Guide | — | Help | [getting-started](../getting-started/index.md) |
| `help.rtos_help` | FreeRTOS Guide | — | Help | [getting-started](../getting-started/index.md) |
| `help.troubleshoot` | Troubleshooting | — | Help | [getting-started](../getting-started/index.md) |
| `help.release_notes` | Release Notes | — | Help | [getting-started](../getting-started/index.md) |
| `help.licenses` | License and Third-Party Notices | — | Help | [getting-started](../getting-started/index.md) |
| `help.issue` | Report an Issue… | — | Help | [getting-started](../getting-started/index.md) |
| `help.about` | About ForgeM | — | Help | [getting-started](../getting-started/index.md) |
| `view.panel.project` | Project | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.search` | Search | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.toolbar` | Tool Bar | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.build` | Build | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.output` | Output | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.console` | Debug Console | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.registers` | Registers | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.watch` | Watch | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.stack` | Call Stack | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.breakpoints` | Breakpoints | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.memory` | Memory | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.disassembly` | Disassembly | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.peripherals` | Peripherals | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.rtos` | RTOS | — | Panels | [workspace](../user-guide/workspace.md) |
| `view.panel.analyzer` | Logic Analyzer | — | Panels | [workspace](../user-guide/workspace.md) |

135 registered commands. Defaults are tested for ambiguity.

¹ Line-editing command: its shortcut works only while a source editor has keyboard focus,
so dropdowns and text fields keep keys such as Alt+Down and Ctrl+D.
