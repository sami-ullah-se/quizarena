"""Sample questions in four domains. Each row: topic, question, correct answer, three wrong answers.
The correct answer is moved to a different position (A to D) for each question."""
import hashlib

DEVOPS = [
    ("Docker", "Which Dockerfile instruction sets the default command that runs when a container starts?",
     "CMD", ["RUN", "COPY", "EXPOSE"]),
    ("Docker", "What is the main benefit of a multi-stage Docker build?",
     "A smaller final image without build tools", ["Faster container networking", "Running several containers in one image", "Encrypted image layers"]),
    ("Docker", "What does a .dockerignore file do?",
     "Keeps files out of the build context sent to Docker", ["Hides containers from docker ps", "Stops a container from logging", "Lists images that may not be pulled"]),
    ("Kubernetes", "Which Kubernetes object keeps a chosen number of identical pods running and supports rolling updates?",
     "Deployment", ["Service", "ConfigMap", "Namespace"]),
    ("Kubernetes", "Which Kubernetes Service type gets a public IP address from the cloud provider?",
     "LoadBalancer", ["ClusterIP", "NodePort", "ExternalName"]),
    ("Kubernetes", "What happens when a container's liveness probe keeps failing?",
     "Kubernetes restarts the container", ["The pod stops receiving traffic but keeps running", "The Deployment is deleted", "A new node is added"]),
    ("Kubernetes", "What does 'kubectl rollout undo deployment/app' do?",
     "Returns the Deployment to its previous revision", ["Deletes all pods of the Deployment", "Undoes the last kubectl apply for every resource", "Restarts the node the pod runs on"]),
    ("Kubernetes", "What does a HorizontalPodAutoscaler compare to decide how many pods to run?",
     "Measured CPU use against the CPU the pods request", ["The number of nodes in the cluster", "The size of the container image", "The number of open pull requests"]),
    ("Kubernetes", "Why does a database in Kubernetes use a PersistentVolumeClaim?",
     "Its data survives when the pod is replaced", ["It stores the database password", "It opens the database port to the internet", "It makes the pod start faster"]),
    ("Jenkins", "In a declarative Jenkinsfile, which top-level block contains the stages?",
     "pipeline", ["node", "job", "workflow"]),
    ("CI/CD", "Which trigger starts a Jenkins build within seconds of a push to GitHub?",
     "A GitHub webhook", ["Poll SCM every hour", "A nightly cron schedule", "Pressing Build Now"]),
    ("CI/CD", "In continuous deployment, a change that passes all pipeline stages is ...",
     "released to production automatically", ["released after a manual approval", "built but never released", "sent back to the developer"]),
]

MACHINE_LEARNING = [
    ("Supervised learning", "Training a model on examples that already have the correct labels is called ...",
     "supervised learning", ["unsupervised learning", "reinforcement learning", "clustering"]),
    ("Unsupervised learning", "k-means clustering is an example of ...",
     "unsupervised learning", ["supervised classification", "reinforcement learning", "linear regression"]),
    ("Overfitting", "A model scores very well on training data but badly on new data. This is ...",
     "overfitting", ["underfitting", "normalisation", "data augmentation"]),
    ("Overfitting", "Which technique helps to reduce overfitting?",
     "L2 regularisation", ["Adding more polynomial features", "Removing the validation set", "Training many more epochs on the same data"]),
    ("Metrics", "Precision is calculated as ...",
     "TP / (TP + FP)", ["TP / (TP + FN)", "(TP + TN) / all predictions", "FP / (FP + TN)"]),
    ("Metrics", "Recall (sensitivity) is calculated as ...",
     "TP / (TP + FN)", ["TP / (TP + FP)", "(TP + TN) / all predictions", "TN / (TN + FP)"]),
    ("Metrics", "In a dataset where 99% of the cases are negative, why can accuracy be misleading?",
     "A model that always predicts negative already reaches 99%", ["Accuracy cannot be calculated for two classes", "Accuracy ignores the true negatives", "Accuracy is always 50% on such data"]),
    ("Metrics", "Which metric suits a regression model that predicts house prices?",
     "Root mean squared error (RMSE)", ["F1 score", "Precision", "Confusion matrix"]),
    ("Evaluation", "What is k-fold cross-validation used for?",
     "Estimating how well a model works on unseen data", ["Labelling data automatically", "Adding more training data", "Choosing the number of clusters in k-means"]),
    ("Bias and variance", "A straight-line model fitted to clearly curved data has ...",
     "high bias", ["high variance", "no error at all", "perfect generalisation"]),
    ("Dimensionality reduction", "Principal Component Analysis (PCA) is mainly used for ...",
     "reducing the number of features", ["labelling data", "classifying images", "tuning the learning rate"]),
    ("Optimisation", "What can happen when the learning rate of gradient descent is far too high?",
     "The loss jumps around or grows instead of shrinking", ["Training always finishes faster and better", "The model can no longer overfit", "Nothing changes"]),
]

ARTIFICIAL_INTELLIGENCE = [
    ("Search", "Breadth-first search on an unweighted graph finds ...",
     "a path with the fewest edges", ["the path with the lowest cost in any weighted graph", "the deepest node first", "only paths that contain a cycle"]),
    ("Search", "Which data structure does depth-first search use for the nodes still to visit?",
     "A stack (last in, first out)", ["A queue (first in, first out)", "A priority queue ordered by path cost", "A sorted array"]),
    ("Search", "Uniform-cost search always expands the node with the ...",
     "lowest path cost g(n)", ["lowest heuristic value h(n)", "greatest depth", "most children"]),
    ("Heuristics", "A* search computes f(n) for each node as ...",
     "g(n) + h(n)", ["g(n) only", "h(n) only", "g(n) × h(n)"]),
    ("Heuristics", "A* tree search is guaranteed to find an optimal path when its heuristic is ...",
     "admissible: it never overestimates the real cost", ["always larger than the real cost", "chosen at random", "zero only at the start node"]),
    ("Heuristics", "Greedy best-first search chooses the next node using ...",
     "only the heuristic h(n)", ["only the path cost g(n)", "g(n) + h(n)", "a random choice"]),
    ("Agents", "A rational agent is one that ...",
     "acts to maximise its expected performance measure", ["always knows the complete state of the world", "never makes a mistake", "copies human thinking exactly"]),
    ("Agents", "An environment is fully observable when ...",
     "the agent's sensors give it the complete state at each moment", ["the agent is the only agent in it", "it never changes", "every action has a random result"]),
    ("Games", "Minimax search is designed for ...",
     "two-player games where one player's gain is the other's loss", ["clustering unlabelled data", "sorting large lists", "image classification"]),
    ("Games", "Alpha-beta pruning ...",
     "skips branches that cannot change the minimax decision", ["changes the minimax result to save time", "works only in one-player games", "adds randomness to the search"]),
    ("Neural networks", "Which function can a single-layer perceptron NOT learn?",
     "XOR", ["AND", "OR", "NOT"]),
    ("Neural networks", "Why does a neural network use non-linear activation functions such as ReLU?",
     "Without them, many layers act like one linear layer", ["They store the training data", "They set the learning rate", "They remove the need for weights"]),
    ("Neural networks", "Backpropagation computes ...",
     "the gradient of the loss with respect to each weight", ["the best network architecture", "the labels of the training data", "the accuracy on the test set"]),
]

COMPUTER_SCIENCE = [
    ("Algorithms", "What is the time complexity of binary search on a sorted array?",
     "O(log n)", ["O(n)", "O(n log n)", "O(1)"]),
    ("Algorithms", "What is the worst-case time complexity of quicksort?",
     "O(n²)", ["O(n log n)", "O(n)", "O(log n)"]),
    ("Data structures", "What is the average time to look up a key in a hash table?",
     "O(1)", ["O(n)", "O(log n)", "O(n²)"]),
    ("Operating systems", "Which of these is one of the four necessary conditions for a deadlock?",
     "Circular wait", ["Preemption of resources", "Unlimited resources", "Round-robin scheduling"]),
    ("Operating systems", "How do threads of the same process differ from separate processes?",
     "Threads share the memory of their process", ["Threads never share memory", "A process can have only one thread", "Each thread has its own address space"]),
    ("Databases", "What is the main goal of database normalisation?",
     "Less duplicated data and fewer update anomalies", ["Faster queries in every case", "Encrypting the data", "Removing primary keys"]),
    ("Databases", "In ACID transactions, what does the I stand for?",
     "Isolation", ["Integrity", "Indexing", "Identity"]),
    ("Databases", "Which SQL join returns only the rows that have a match in both tables?",
     "INNER JOIN", ["LEFT JOIN", "FULL OUTER JOIN", "CROSS JOIN"]),
    ("Networking", "Which protocol provides reliable, ordered delivery of data?",
     "TCP", ["UDP", "IP", "ICMP"]),
    ("Networking", "What is the default port for HTTPS?",
     "443", ["80", "22", "8080"]),
    ("Networking", "What does DNS do?",
     "Translates domain names into IP addresses", ["Assigns IP addresses to devices", "Encrypts web traffic", "Forwards packets between networks"]),
    ("OOP", "Polymorphism in object-oriented programming means ...",
     "the same method call behaves differently depending on the object's class", ["a class hides its data from other classes", "a class creates exactly one object", "a variable can never change its type"]),
    ("OOP", "Encapsulation means ...",
     "keeping data and the methods that use it together and limiting direct access to the data", ["a class inherits from several parents", "objects are copied when passed to a method", "all fields are public"]),
]

SAMPLES = {
    "DevOps": DEVOPS,
    "Machine Learning": MACHINE_LEARNING,
    "Artificial Intelligence": ARTIFICIAL_INTELLIGENCE,
    "Computer Science": COMPUTER_SCIENCE,
}


def seed_questions():
    questions = []
    for category, rows in SAMPLES.items():
        for topic, text, correct, wrong in rows:
            # Same position every time for the same question, so seeding stays repeatable.
            position = hashlib.sha256(text.encode()).digest()[0] % 4
            options = wrong[:position] + [correct] + wrong[position:]
            questions.append({"category": category, "topic": topic, "question": text,
                              "options": options, "answer": position})
    return questions
