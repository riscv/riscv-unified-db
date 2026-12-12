# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Logic for ``definedBy`` and other conditions.

A condition says when something exists, for example "extension Zicsr and MXLEN = 64". This
package parses conditions, evaluates them with three-valued logic, gives the allowed values
of each parameter (domains), and answers satisfiability questions with the Z3 solver.
"""
