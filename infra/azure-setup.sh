#!/usr/bin/env bash
# Creates everything on Azure: an AKS cluster for the app and an Ubuntu VM for Jenkins.
# Run from the project folder, in Azure Cloud Shell or Git Bash after "az login":
#   bash infra/azure-setup.sh <your public IP from https://ifconfig.me>
set -euo pipefail

MY_IP="${1:?Give your public IP address, e.g. bash infra/azure-setup.sh 203.0.113.7}"
RG=quizarena-rg
LOCATION="${LOCATION:-uaenorth}"           # change if your subscription refuses this region
AKS_NODE_SIZE="${AKS_NODE_SIZE:-Standard_B2s}"
JENKINS_SIZE="${JENKINS_SIZE:-Standard_B2s}"
PYTHON=$(command -v python3 || command -v python)

echo "1/5 Resource group"
az group create -n "$RG" -l "$LOCATION" -o none

echo "2/5 AKS cluster with one node (about 5 minutes)"
az aks create -g "$RG" -n quizarena-aks --node-count 1 --node-vm-size "$AKS_NODE_SIZE" \
  --tier free --generate-ssh-keys -o none
az aks get-credentials -g "$RG" -n quizarena-aks --file aks-kubeconfig --overwrite-existing

echo "3/5 Namespace and Secret with random values (never stored in Git)"
export KUBECONFIG="$PWD/aks-kubeconfig"
kubectl apply -f k8s/namespace.yaml
if ! kubectl -n quizarena get secret quizarena-secrets >/dev/null 2>&1; then
  PASSWORD=$(openssl rand -hex 16)
  kubectl -n quizarena create secret generic quizarena-secrets \
    --from-literal=POSTGRES_PASSWORD="$PASSWORD" \
    --from-literal=DATABASE_URL="postgresql://quiz:${PASSWORD}@postgres:5432/quizarena" \
    --from-literal=ADMIN_KEY="$(openssl rand -hex 6)"
fi

echo "4/5 Jenkins VM (software installs itself in the background, about 5 minutes)"
az vm create -g "$RG" -n jenkins-vm --image Ubuntu2404 --size "$JENKINS_SIZE" \
  --admin-username azureuser --generate-ssh-keys --public-ip-sku Standard \
  --custom-data infra/jenkins-vm.sh -o none

echo "5/5 Firewall: SSH and Jenkins only from you, plus GitHub webhooks to Jenkins"
NSG=jenkins-vmNSG
az network nsg rule update -g "$RG" --nsg-name "$NSG" -n default-allow-ssh \
  --source-address-prefixes "$MY_IP/32" -o none
az network nsg rule create -g "$RG" --nsg-name "$NSG" -n jenkins-from-me --priority 1010 \
  --protocol Tcp --destination-port-ranges 8080 --source-address-prefixes "$MY_IP/32" -o none
HOOKS=$(curl -fsSL https://api.github.com/meta \
  | "$PYTHON" -c "import json,sys; print(' '.join(c for c in json.load(sys.stdin)['hooks'] if ':' not in c))")
# shellcheck disable=SC2086  # one argument per address range
az network nsg rule create -g "$RG" --nsg-name "$NSG" -n jenkins-from-github --priority 1020 \
  --protocol Tcp --destination-port-ranges 8080 --source-address-prefixes $HOOKS -o none

JENKINS_IP=$(az vm show -d -g "$RG" -n jenkins-vm --query publicIps -o tsv)
cat <<EOF

Done.
  Jenkins:       http://$JENKINS_IP:8080   (first password: ssh azureuser@$JENKINS_IP sudo cat /var/lib/jenkins/secrets/initialAdminPassword)
  Cluster key:   ./aks-kubeconfig   -> upload to Jenkins as Secret file "aks-kubeconfig", then delete it
  Admin key:     kubectl --kubeconfig aks-kubeconfig -n quizarena get secret quizarena-secrets -o jsonpath='{.data.ADMIN_KEY}' | base64 -d
  App address:   after the first deploy: kubectl --kubeconfig aks-kubeconfig -n quizarena get service quizarena
EOF
