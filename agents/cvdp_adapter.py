from datasets import load_dataset


class CVDPAdapter:
    """
    Adapter for CVDP dataset.
    Use Hugging Face 'datasets' library to load tasks.
    """

    def __init__(self, split: str = "test"):
        self.dataset = load_dataset("nvidia/cvdp-benchmark-dataset", split=split)

    def get_task(self, task_id: str) -> dict:
        """
        Retrieve a single task by its 'task_id' field.
        Return None if not found.
        """
        for task in self.dataset:
            if task.get("task_id") == task_id:
                return task
        return None
