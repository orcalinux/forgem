"""Simulation engines behind one contract.

``contracts``  what every engine adapter provides and the capabilities it may declare
``session``    the lifecycle of one running engine process (states, cleanup)
``ports``      ports handed to sessions in this process, so two sessions never share one
``registry``   the installed adapters and the rule that picks one for a target
``qemu``, ``renode``  the two adapters ForgeM ships

This package is part of the domain layer: it must not import ``forgem.ui`` or Qt.
Nothing is imported here so that ``forgem.core.simulator`` can use ``ports``
without an import cycle.
"""
