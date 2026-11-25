"""The OPDly extraction service (D-0006, D-0017).

It takes jobs from a queue, reads a scan or a piece of text, and sends the main
backend suggestions: never decisions (D-0004). It runs apart from the backend,
so it can sit on a machine in the clinic with a local model, or in the cloud.
"""
